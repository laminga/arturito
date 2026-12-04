"""Estado de una corrida: opciones del CLI, contexto compartido por el escenario y cierre con reportes."""

import atexit
import dataclasses
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import constants
from .browser import BrowserManager
from .checks import SEVERITY_HIGH, Finding
from .config import load_config, parse_device
from .errors import GuardError
from .recorder import Recorder
from .report import SCENARIO_SOURCE, TRACE, pack_run, run_timestamp, write_run_files
from .server_errors import ServerErrorLog, alias_of_user
from .session import RouteTable
from .snapshots import SnapshotWriter
from .spec_context import SpecResolver
from .watchdog import Watchdog


@dataclass
class RunOptions:
    config_path: object = None
    # Valores de las opciones propias del adaptador (ver Application.add_run_arguments).
    adapter_options: dict = field(default_factory=dict)
    headless: object = None
    # None: lo decide [browser] device del .ini (por omisión, computadora).
    device: object = None
    slow_mo_ms: object = None
    idle_seconds: object = None
    no_pack: bool = False
    pause_on_snap: bool = False
    dry_run_reset: bool = False
    # None: lo decide [run] cleanup del .ini (por omisión, se limpia al terminar bien).
    cleanup_after: object = None
    script_path: object = None


ENVIRONMENT_SCRIPT = """
() => {
	const read = (name) => {
		const meta = document.querySelector('meta[name="' + name + '"]');
		if (meta === null) {
			return '';
		}
		return meta.getAttribute('content') || '';
	};
	return { debug: read('%s'), ambiente: read('%s') };
}
""" % (constants.META_DEBUG, constants.META_ENVIRONMENT)

_options = RunOptions()
_active_run = None
_hook_installed = False
_exit_hook_installed = False


def _secret_values(config):
    """Valores que no deben llegar a un informe aunque el sitio los haya registrado en su log."""
    values = [account.password.reveal() for account in config.accounts.values()]
    values.append(config.environment_key.reveal())
    values.extend(config.application.secret_values(config))
    return values


def configure(options):
    global _options
    _options = options


def current_options():
    return _options


def active_run():
    return _active_run


class RunContext:
    def __init__(self, scenario, config, options, output_dir):
        self.scenario = scenario
        self.config = config
        self.options = options
        self.output_dir = Path(output_dir)
        self.recorder = Recorder()
        self.routes = RouteTable(config.application.routes())
        fit_width = None
        if config.is_mobile:
            fit_width = config.active_viewport[0]
        self.snapshots = SnapshotWriter(
            output_dir, fit_width=fit_width, behavior_prefixes=config.application.behavior_attribute_prefixes
        )
        self.spec = SpecResolver(
            config.specs_dir, config.application.spec_map(), config.application.spec_glossary_references
        )
        self.natural_key = scenario.natural_key
        self.pause_on_snap = options.pause_on_snap
        self.spec_refs = list(scenario.spec_refs)
        self.simulated_now = None
        self.environment = None
        self.last_alias = None
        self.finished = False
        self.exit_code = 0
        self.server_errors = ServerErrorLog(config.storage_path, _secret_values(config))
        self._cleanup_started_at = None
        self.watchdog = Watchdog(
            config.watchdog_idle_seconds,
            config.watchdog_countdown_seconds,
            self._describe_state,
            self.output_dir / constants.WATCHDOG_ABANDONED_FILE,
        )
        self._browser = BrowserManager(
            config, scenario.id, headless=options.headless, slow_mo_ms=options.slow_mo_ms, watchdog=self.watchdog
        )
        self._browser_started = False

    def context_for(self, alias):
        if self._browser_started == False:
            self._browser.__enter__()
            self._browser_started = True
            self.watchdog.beat()
            self.watchdog.start()
        self.last_alias = alias
        return self._browser.context_for(alias)

    def beat(self):
        """Avance de la corrida: reinicia la vigilancia de inactividad."""
        self.watchdog.beat()

    @property
    def debug_mode(self):
        """'on', 'off' o None si el servidor no informó su modo debug."""
        if self.environment is None:
            return None
        return self.environment["debug"]

    @property
    def cleanup_after(self):
        if self.options.cleanup_after is None:
            return self.config.cleanup_after
        return self.options.cleanup_after

    def observe_environment(self, page):
        """Lee del <head> el modo debug y el ambiente que informa el servidor; la primera lectura es la que vale."""
        if self.environment is not None:
            return
        found = page.evaluate(ENVIRONMENT_SCRIPT)
        if found["debug"] == "":
            return
        self.environment = found
        self.recorder.info("entorno del sitio: ambiente «%s», debug %s" % (found["ambiente"], found["debug"]))
        self._enforce_debug_requirement()

    def _enforce_debug_requirement(self):
        required = self.config.require_debug
        if required != constants.DEBUG_ANY and self.environment["debug"] != required:
            raise GuardError(
                "El sitio está con debug %s y esta corrida exige debug %s ([target] debug en %s). "
                "Para cambiar el modo de la instancia, vea «Corridas sin modo debug» en el README."
                % (self.environment["debug"], required, constants.INI_FILE_NAME)
            )

    def require_environment_known(self):
        if self.config.require_debug != constants.DEBUG_ANY and self.environment is None:
            raise GuardError(
                "No se pudo verificar el modo debug del sitio (falta el metadato %s en las páginas): "
                "la corrida exige debug %s. %s"
                % (constants.META_DEBUG, self.config.require_debug, constants.DEBUG_UNKNOWN_REMEDY)
            )

    def _describe_state(self):
        recent = self.recorder.all_actions[-5:]
        return {
            "scenario": self.scenario.id,
            "last_alias": self.last_alias,
            "last_actions": [action.to_dict() for action in recent],
        }

    def external_blocked(self):
        return self._browser.external.summary()

    def emergency_close(self):
        """Cierre garantizado: el navegador no queda abierto aunque la corrida termine de forma anormal."""
        self.watchdog.stop()
        if self._browser_started:
            self._browser.close()
            self._browser_started = False

    def discard_pending_events(self):
        """Los eventos de la preparación (por ejemplo, el 404 esperado al buscar algo que todavía no existe) no son hallazgos."""
        if self._browser_started:
            self._browser.discard_all()

    def can_operate_browser(self):
        """El navegador sigue abierto y la vigilancia de inactividad no lo cerró."""
        if self._browser_started == False or self.watchdog.fired:
            return False
        return self._browser.is_alive()

    def begin_cleanup(self):
        if self._cleanup_started_at is None:
            self._cleanup_started_at = time.time()
        if self._browser_started:
            self._browser.begin_cleanup()

    def end_cleanup(self):
        """Lo que ocurre al borrar lo creado por el escenario no es parte de lo evaluado."""
        if self._browser_started:
            self._browser.end_cleanup()

    def register_spec_refs(self, references):
        for reference in references:
            self.spec.resolve(reference)
            if reference not in self.spec_refs:
                self.spec_refs.append(reference)

    def events(self):
        if self._browser_started:
            return self._browser.all_events()
        return []

    def expected_statuses(self):
        if self._browser_started:
            return self._browser.all_expected()
        return []

    def finish(self, failure=None, dry_run=False):
        if self.finished:
            return
        self.finished = True
        failure_text = None
        if failure is not None and dry_run == False:
            failure_text = "%s: %s" % (type(failure).__name__, failure)
        if self.watchdog.fired:
            failure_text = "INACTIVIDAD: %s (%s)" % (self.watchdog.fired_reason, failure_text)
            self.recorder.warn(self.watchdog.fired_reason)
        if failure_text is not None and self._browser_started and self.last_alias is not None:
            if self._browser.is_alive():
                self._browser.save_trace(self.last_alias, self.output_dir / TRACE)
        events = self.events()
        expected = self.expected_statuses()
        blocked = self.external_blocked()
        server_errors = self._collect_server_errors()
        self.emergency_close()
        write_run_files(
            self.output_dir,
            self._info(blocked, expected, server_errors),
            self.recorder,
            events,
            failure_text,
            self._context_markdown(),
        )
        self.exit_code = 0
        if failure_text is not None or len(self.recorder.mechanical_failures()) > 0:
            self.exit_code = 1
        self.recorder.info("resultados en %s" % self.output_dir)
        if self.options.no_pack == False and self.scenario.is_sensitive() == False:
            summary = pack_run(self.output_dir)
            self.recorder.info("paquete para el evaluador: %s" % summary["path"])

    def _collect_server_errors(self):
        """Cada error que el sitio registró durante la corrida es un hallazgo alto, atribuido al paso y a la cuenta."""
        reading = self.server_errors.read(self._cleanup_started_at)
        for error in reading.errors:
            self.recorder.friction(
                alias_of_user(self.config.accounts, error.user),
                Finding(
                    kind=constants.SERVER_ERROR_FINDING_KIND,
                    severity=SEVERITY_HIGH,
                    message="El servidor registró un error en su log mientras corría el escenario.",
                    evidence="%s — %s" % (error.summary, error.url),
                ),
                step=self.recorder.step_at(error.written_at),
            )
        return reading

    def _context_markdown(self):
        return self.spec.build_context(self.spec_refs)

    def _info(self, external_blocked, expected_statuses, server_errors):
        scenario = self.scenario
        return {
            "server_errors": server_errors.to_dict(include_text=True),
            "external_blocked": external_blocked,
            "expected_statuses": expected_statuses,
            "scenario_id": scenario.id,
            "goal": scenario.goal,
            "started": run_timestamp(),
            "datasets": scenario.dataset_names(),
            "accounts": list(scenario.accounts),
            "natural_key": scenario.natural_key,
            "simulated_now": self.simulated_now,
            "sensitive": scenario.is_sensitive(),
            "spec_refs": list(self.spec_refs),
            "environment": self.environment,
            "application": self.config.application.title,
            "device": self._device_info(),
            "scenario_source": self._copy_scenario_source(),
        }

    def _device_info(self):
        width, height = self.config.active_viewport
        return {"name": self.config.device, "width": width, "height": height}

    def _copy_scenario_source(self):
        """El código del escenario viaja con la evidencia: permite juzgar la validez del test."""
        script_path = self.options.script_path
        if script_path is None:
            return None
        source = Path(script_path).read_text(encoding="utf-8")
        (self.output_dir / SCENARIO_SOURCE).write_text(source, encoding="utf-8")
        return SCENARIO_SOURCE


def start_run(scenario):
    """Crea el contexto de la corrida del escenario: carga la configuración y la carpeta de salida."""
    global _active_run
    options = current_options()
    config = load_config(options.config_path)
    if options.idle_seconds is not None:
        config = dataclasses.replace(config, watchdog_idle_seconds=options.idle_seconds)
    if options.device is not None:
        config = dataclasses.replace(config, device=parse_device(options.device))
    if scenario.screen is not None:
        config = config.for_screen(scenario.screen)
    output_dir = config.out_dir / scenario.id / run_timestamp()
    output_dir.mkdir(parents=True, exist_ok=True)
    _active_run = RunContext(scenario, config, options, output_dir)
    _install_failure_hook()
    _install_close_at_exit()
    return _active_run


def _install_failure_hook():
    """En una ejecución directa del script, una excepción sin capturar también deja el informe de la corrida."""
    global _hook_installed
    if _hook_installed:
        return
    _hook_installed = True
    previous = sys.excepthook

    def hook(exc_type, exc_value, traceback):
        run = active_run()
        if run is not None and run.finished == False:
            run.scenario.fail(exc_value)
        previous(exc_type, exc_value, traceback)

    sys.excepthook = hook


def _install_close_at_exit():
    global _exit_hook_installed
    if _exit_hook_installed:
        return
    _exit_hook_installed = True
    atexit.register(shutdown)


def shutdown():
    """Cierra el navegador de la corrida activa, si lo hubiera. Es seguro llamarlo más de una vez."""
    run = active_run()
    if run is not None:
        run.emergency_close()


def reset_for_tests():
    global _active_run, _options, _hook_installed
    shutdown()
    _active_run = None
    _options = RunOptions()
    _hook_installed = False
    if sys.excepthook is not sys.__excepthook__:
        sys.excepthook = sys.__excepthook__
