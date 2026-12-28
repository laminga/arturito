"""Línea de comandos: run, pack y doctor, más los comandos que sume el adaptador."""

import argparse
import ast
import configparser
import runpy
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from . import constants, runtime
from .application import Application, adapter_dir_from_ini, load_application
from .config import load_config
from .errors import ArturitoError, ScenarioSkipped
from .fixtures import DryRunCompleted
from .guards import check_host
from .report import MANIFEST, pack_runs
from .spec_context import SpecResolver

DOCTOR_TIMEOUT_SECONDS = 15


def application_for(config_path):
    """El adaptador se conoce antes de leer la línea de comandos completa, porque puede sumarle opciones."""
    ini_path = Path(config_path or Path.cwd() / constants.INI_FILE_NAME)
    if ini_path.exists() == False:
        return Application()
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    parser.read(ini_path, encoding="utf-8")
    adapter_dir, required = adapter_dir_from_ini(parser, ini_path.parent)
    return load_application(adapter_dir, required=required)


def build_parser(application):
    parser = argparse.ArgumentParser(prog=constants.NAME, description="Harness de integración visual-cualitativo.")
    parser.add_argument("--config", default=None, help="Ruta de %s (por omisión, el del directorio actual)." % constants.INI_FILE_NAME)
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="Ejecuta un escenario o una carpeta de escenarios.")
    run.add_argument("target")
    run.add_argument("--tag", default=None)
    mode = run.add_mutually_exclusive_group()
    mode.add_argument("--head", "--headed", dest="headless", action="store_const", const=False, default=None,
                      help="Navegador visible (es el valor por omisión).")
    mode.add_argument("--headless", dest="headless", action="store_const", const=True,
                      help="Navegador sin ventana.")
    device = run.add_mutually_exclusive_group()
    device.add_argument("--device", dest="device", choices=constants.DEVICES, default=None,
                        help="Dispositivo con que se navega y se captura (por omisión, el de [browser] device del .ini).")
    device.add_argument("--mobile", dest="device", action="store_const", const=constants.DEVICE_MOBILE,
                        help="Navega y captura como un celular (atajo de --device mobile).")
    device.add_argument("--desktop", dest="device", action="store_const", const=constants.DEVICE_DESKTOP,
                        help="Navega y captura como una computadora (atajo de --device desktop).")
    run.add_argument("--slowmo", type=int, default=None, help="Pausa en milisegundos entre acciones del navegador.")
    run.add_argument("--idle-seconds", type=int, default=None,
                     help="Segundos sin avance antes de la cuenta regresiva de cierre (0 la desactiva).")
    run.add_argument("--pause-on-snap", action="store_true")
    run.add_argument("--dry-run-reset", action="store_true")
    cleanup = run.add_mutually_exclusive_group()
    cleanup.add_argument("--cleanup-after", dest="cleanup_after", action="store_const", const=True, default=None,
                         help="Borra lo que el escenario creó al terminar bien (es el valor por omisión).")
    cleanup.add_argument("--keep-data", dest="cleanup_after", action="store_const", const=False,
                         help="Conserva lo que el escenario creó, para revisarlo en el sitio.")
    run.add_argument("--no-pack", action="store_true", help="No arma pack.zip al terminar.")
    forwarded = application.add_run_arguments(run)
    run.set_defaults(forwarded_options=forwarded)

    pack = commands.add_parser("pack", help="Empaqueta una o más corridas para subirlas al evaluador.")
    pack.add_argument("run_dirs", nargs="+")
    pack.add_argument("--output", default=None, help="Ruta del zip (por omisión, evaluacion_<fecha>.zip en la carpeta de salida).")
    pack.add_argument("--allow-sensitive", action="store_true")

    commands.add_parser("doctor", help="Verifica la configuración, las guardas, el sitio y las referencias a la especificación.")
    handlers = application.add_commands(commands)
    return parser, handlers


def options_from(arguments):
    adapter_options = {}
    for flag, attribute in getattr(arguments, "forwarded_options", []):
        adapter_options[attribute] = getattr(arguments, attribute)
    return runtime.RunOptions(
        config_path=arguments.config,
        adapter_options=adapter_options,
        headless=getattr(arguments, "headless", None),
        device=getattr(arguments, "device", None),
        slow_mo_ms=getattr(arguments, "slowmo", None),
        idle_seconds=getattr(arguments, "idle_seconds", None),
        pause_on_snap=getattr(arguments, "pause_on_snap", False),
        dry_run_reset=getattr(arguments, "dry_run_reset", False),
        cleanup_after=getattr(arguments, "cleanup_after", None),
        no_pack=getattr(arguments, "no_pack", False),
    )


def declared_tags(script_path):
    """Lee la constante TAGS del script sin ejecutarlo."""
    tree = ast.parse(Path(script_path).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "TAGS":
                    return list(ast.literal_eval(node.value))
    return []


def collect_scripts(target, tag):
    path = Path(target)
    if path.is_file():
        return [path]
    scripts = sorted(item for item in path.glob("*.py") if item.name.startswith("_") == False)
    if tag is None:
        return scripts
    return [script for script in scripts if tag in declared_tags(script)]


def run_script(script_path, options):
    """Ejecuta un escenario en este proceso y devuelve el código de salida."""
    runtime.reset_for_tests()
    options.script_path = script_path
    runtime.configure(options)
    try:
        return _execute_script(script_path)
    finally:
        runtime.shutdown()


def _execute_script(script_path):
    try:
        runpy.run_path(str(script_path), run_name="__main__")
    except ScenarioSkipped as skipped:
        print("OMITIDO: %s" % skipped)
        return 0
    except DryRunCompleted as stop:
        run = runtime.active_run()
        run.scenario.fail(stop)
        print("--dry-run-reset: no se borró nada.")
        return 0
    except ArturitoError as error:
        return _finish_with_failure(error)
    except Exception as error:
        return _finish_with_failure(error)
    run = runtime.active_run()
    if run is None:
        print("El script no creó ningún Scenario.")
        return 2
    if run.finished == False:
        print("AVISO: el escenario no llamó a finish(); se cierra la corrida.")
        run.scenario.finish()
    return run.exit_code


def _finish_with_failure(error):
    run = runtime.active_run()
    print("FALLA: %s: %s" % (type(error).__name__, error))
    if run is None:
        return 2
    run.scenario.fail(error)
    return run.exit_code


def command_run(arguments):
    scripts = collect_scripts(arguments.target, arguments.tag)
    if len(scripts) == 0:
        print("No hay escenarios para ejecutar en '%s'." % arguments.target)
        return 2
    if len(scripts) == 1 and Path(arguments.target).is_file():
        return run_script(scripts[0], options_from(arguments))
    return run_many(scripts, arguments)


def run_many(scripts, arguments):
    """Cada escenario corre en su propio proceso, con las mismas opciones; al final se arma un paquete único."""
    started = time.time()
    worst = 0
    for script in scripts:
        code = subprocess.call(build_child_command(arguments, script))
        if code > worst:
            worst = code
    if arguments.no_pack == False:
        _pack_runs_since(arguments.config, started)
    return worst


def build_child_command(arguments, script):
    """Línea de comandos que corre un solo escenario con las mismas opciones que recibió `run`."""
    command = [sys.executable, "-m", constants.NAME]
    if arguments.config is not None:
        command += ["--config", str(arguments.config)]
    command += ["run", str(script)]
    if arguments.headless == True:
        command.append("--headless")
    if arguments.headless == False:
        command.append("--head")
    valued_options = [
        ("--device", arguments.device),
        ("--slowmo", arguments.slowmo),
        ("--idle-seconds", arguments.idle_seconds),
    ]
    for flag, attribute in getattr(arguments, "forwarded_options", []):
        valued_options.append((flag, getattr(arguments, attribute)))
    for flag, value in valued_options:
        if value is not None:
            command += [flag, str(value)]
    switches = (
        ("--pause-on-snap", arguments.pause_on_snap),
        ("--dry-run-reset", arguments.dry_run_reset),
        ("--cleanup-after", arguments.cleanup_after == True),
        ("--keep-data", arguments.cleanup_after == False),
    )
    for flag, enabled in switches:
        if enabled:
            command.append(flag)
    return command


def _pack_runs_since(config_path, started):
    config = load_config(config_path)
    run_dirs = []
    for manifest in sorted(config.out_dir.glob("*/*/" + MANIFEST)):
        if manifest.stat().st_mtime >= started:
            run_dirs.append(manifest.parent)
    if len(run_dirs) == 0:
        return
    target = config.out_dir / ("evaluacion_%s.zip" % datetime.now().strftime("%Y%m%d-%H%M%S"))
    summary = pack_runs(run_dirs, target, allow_sensitive=False)
    print("Paquete de %d corrida/s para el evaluador: %s" % (len(run_dirs), summary["path"]))


def command_pack(arguments):
    run_dirs = [Path(item) for item in arguments.run_dirs]
    if arguments.output is not None:
        target = Path(arguments.output)
    else:
        target = run_dirs[0].parent / ("evaluacion_%s.zip" % datetime.now().strftime("%Y%m%d-%H%M%S"))
    summary = pack_runs(run_dirs, target, allow_sensitive=arguments.allow_sensitive)
    print("Paquete: %s" % summary["path"])
    print(
        "%d archivo/s (%d imagen/es), %.1f KB sin comprimir, %.1f KB comprimido."
        % (summary["files"], summary["images"], summary["bytes"] / 1024, summary["zip_bytes"] / 1024)
    )
    return 0


def _tls_context(verifies_certificate):
    context = ssl.create_default_context()
    if verifies_certificate == False:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    return context


def _fetch_page(url, verifies_certificate):
    tls_context = _tls_context(verifies_certificate)
    try:
        with urllib.request.urlopen(url, timeout=DOCTOR_TIMEOUT_SECONDS, context=tls_context) as response:
            return response.status, response.read().decode("utf-8", errors="replace")
    except urllib.error.URLError as error:
        raise ArturitoError("No se pudo abrir %s (%s). Verificar que el sitio esté en marcha." % (url, error.reason)) from error


def command_doctor(arguments):
    config = load_config(arguments.config)
    application = config.application
    check_host(config.base_url, config.allowed_hosts)
    print("Destino: %s (permitido)" % config.base_url)
    print("Prefijos: entidades '%s', direcciones '%s'" % (config.entity_prefix, config.address_prefix))
    browser_mode = "visible"
    if config.headless:
        browser_mode = "sin ventana"
    width, height = config.active_viewport
    print("Navegador: %s, dispositivo %s (%dx%d px), vigilancia de inactividad %d s + cuenta regresiva %d s, recursos externos: %s" % (
        browser_mode, config.device, width, height, config.watchdog_idle_seconds, config.watchdog_countdown_seconds,
        config.external_requests))
    print("Cuentas: %s" % (", ".join(sorted(config.accounts)) or "ninguna"))
    for line in application.doctor_lines(config):
        print(line)
    if application.doctor_spec_reference is not None:
        resolver = SpecResolver(config.specs_dir, application.spec_map(), application.spec_glossary_references)
        resolver.build_context([application.doctor_spec_reference])
        print("Especificación funcional: legible en %s" % config.specs_dir)
    url = config.base_url + application.doctor_path
    status, html = _fetch_page(url, config.verifies_certificate)
    print("Sitio: %s responde %d" % (url, status))
    marker = application.doctor_expected_marker
    if marker is not None:
        if marker not in html:
            print("ERROR: la página no contiene «%s». %s" % (marker, application.instrumentation_missing_causes))
            return 1
        print("Instrumentación: activa")
    if config.require_debug != constants.DEBUG_ANY and constants.META_DEBUG not in html:
        print(
            "ERROR: la corrida exige debug %s y la página no informa su modo (metadato %s). %s"
            % (config.require_debug, constants.META_DEBUG, constants.DEBUG_UNKNOWN_REMEDY)
        )
        return 1
    return 0


def main(argv=None):
    config_finder = argparse.ArgumentParser(add_help=False)
    config_finder.add_argument("--config", default=None)
    found, _ = config_finder.parse_known_args(argv)
    try:
        parser, handlers = build_parser(application_for(found.config))
        arguments = parser.parse_args(argv)
        if arguments.command in handlers:
            return handlers[arguments.command](arguments)
        if arguments.command == "run":
            return command_run(arguments)
        if arguments.command == "pack":
            return command_pack(arguments)
        return command_doctor(arguments)
    except ArturitoError as error:
        print("ERROR: %s" % error)
        return 2
