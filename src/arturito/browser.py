"""Navegador: un contexto por alias de cuenta, recolección de eventos, indicador en pantalla y congelado de animaciones."""

import json
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from . import constants
from .checks import describe_image_response
from .snapshots import freeze_animations_css

RESOURCES = Path(__file__).parent / "resources"
STYLE_SCRIPT = """
(() => {
	const css = %s;
	const install = () => {
		const style = document.createElement('style');
		style.setAttribute('data-arturito-style', 'true');
		style.textContent = css;
		document.head.appendChild(style);
	};
	if (document.readyState === 'loading') {
		document.addEventListener('DOMContentLoaded', install);
	} else {
		install();
	}
})();
"""
# El desplegable nativo de un <select> es una ventana del sistema operativo y no sale en la filmación. Requiere Chromium 135.
FILMABLE_SELECT_CSS = "select, select::picker(select) { appearance: base-select; }"
HUD_CONFIG_PREFIX = "window.__arturitoHudConfig = %s;\n"
HUD_BEAT = "([alias, step]) => window.%s && window.%s.beat(alias, step)" % (constants.HUD_GLOBAL, constants.HUD_GLOBAL)
ABORTED_MARKER = "ERR_ABORTED"
LOAD_FAILURE_TEXT = "Failed to load resource"
PREPARATION_PHASE = "preparación"
CLEANUP_PHASE = "limpieza"
# Eventos de las fases que no forman parte de lo evaluado (por ejemplo, el 404 que confirma que algo ya se borró).
NON_FINDING_PHASES = (PREPARATION_PHASE, CLEANUP_PHASE)


class ExternalRequests:
    """Pedidos a hosts ajenos al destino. En modo «block» se cortan y se cuentan: no son fallas de la aplicación."""

    def __init__(self, allowed_hosts, mode):
        self._allowed = [host.lower() for host in allowed_hosts]
        self._mode = mode
        self.blocked = Counter()

    def is_external(self, url):
        host = urlparse(url).hostname
        if host is None:
            return False
        return host.lower() not in self._allowed

    def was_blocked(self, url):
        return self._mode == "block" and self.is_external(url)

    def handle(self, route):
        url = route.request.url
        if self.was_blocked(url):
            self.blocked[urlparse(url).hostname.lower()] += 1
            route.abort()
        else:
            route.continue_()

    def blocked_hosts(self):
        return sorted(self.blocked)

    def summary(self):
        return ["%s (%d pedidos)" % (host, self.blocked[host]) for host in self.blocked_hosts()]


class EventCollector:
    """Acumula errores de consola, excepciones de página, respuestas HTTP >= 400 y pedidos fallidos."""

    def __init__(self, alias, external):
        self._alias = alias
        self._external = external
        self.events = []
        self._drained = 0
        self.expected = []
        self._page = None
        self._origins = {}
        self._cleanup_from = 0

    def attach(self, page):
        self._page = page
        page.on("request", self._on_request)
        page.on("console", self._on_console)
        page.on("pageerror", self._on_page_error)
        page.on("response", self._on_response)
        page.on("requestfailed", self._on_request_failed)

    def _on_request(self, request):
        """Recuerda desde qué página se pidió cada recurso: una respuesta tardía puede llegar con otra página abierta."""
        if request.is_navigation_request():
            self._origins[request] = request.url
        else:
            self._origins[request] = self._page.url

    def _add(self, kind, message, url="", status=0, origin=None):
        if origin is None:
            origin = self._page.url
        event = {
            "alias": self._alias,
            "kind": kind,
            "message": message,
            "url": url,
            "status": status,
            "origin": origin,
            "external": url != "" and self._external.is_external(url),
            "at": round(time.time(), 3),
        }
        self.events.append(event)

    def _on_console(self, message):
        if message.type == "error":
            url = message.location.get("url", "")
            is_blocked_load = LOAD_FAILURE_TEXT in message.text and self._external.was_blocked(url)
            if is_blocked_load == False:
                self._add("console", message.text, url)

    def _on_page_error(self, error):
        self._add("pageerror", str(error))

    def _on_response(self, response):
        if response.status >= 400:
            origin = self._origins.get(response.request, response.url)
            self._add("http", "%s %s" % (response.status, response.status_text), response.url, response.status, origin)

    def consume_expected(self, url, status):
        """La navegación a `url` debía responder `status`: ese HTTP y su error de consola no son hallazgos.

        Solo alcanza a los eventos que ningún informe recogió todavía. Quedan registrados aparte (`expected`).
        """
        status_text = "status of %d" % status
        pending = self.events[self._drained :]
        kept = []
        for event in pending:
            is_expected_http = event["kind"] == "http" and event["status"] == status and event["url"] == url
            is_expected_console = (
                event["kind"] == "console" and event["url"] == url and status_text in event["message"]
            )
            if is_expected_http or is_expected_console:
                self.expected.append(event)
            else:
                kept.append(event)
        self.events = self.events[: self._drained] + kept

    def record_image_failure(self, probe):
        """Una imagen que no cargó aunque el servidor no haya marcado error: debe verse en el registro de red."""
        message = "imagen que no cargó: %s" % describe_image_response(probe)
        status = probe.get("status", 0)
        self._add("imagen", message, probe.get("src", ""), status)

    def _on_request_failed(self, request):
        failure = request.failure or ""
        if ABORTED_MARKER not in failure and self._external.was_blocked(request.url) == False:
            origin = self._origins.get(request, request.url)
            self._add("requestfailed", failure, request.url, origin=origin)

    def failures_of_page(self, url):
        """Errores de consola, de script y de red de esa página, incluidos los ocurridos durante la preparación."""
        kinds = ("console", "pageerror", "requestfailed")
        return [event for event in self.events if event["origin"] == url and event["kind"] in kinds]

    def drain(self):
        """Eventos ocurridos desde la última llamada."""
        fresh = self.events[self._drained :]
        self._drained = len(self.events)
        return fresh

    def discard(self):
        """Los eventos de la preparación (por ejemplo, el 404 esperado al buscar una entidad previa) no son hallazgos."""
        for event in self.events[self._drained :]:
            event["phase"] = PREPARATION_PHASE
        self._drained = len(self.events)

    def begin_cleanup(self):
        self._cleanup_from = len(self.events)

    def end_cleanup(self):
        """Lo ocurrido desde `begin_cleanup` (por ejemplo, el 404 al comprobar que lo borrado ya no existe) no es un hallazgo."""
        for event in self.events[self._cleanup_from :]:
            event["phase"] = CLEANUP_PHASE
        self._cleanup_from = len(self.events)

    def findings_events(self):
        return [event for event in self.events if event.get("phase") not in NON_FINDING_PHASES]


class ManagedContext:
    def __init__(self, alias, context, page, collector):
        self.alias = alias
        self.context = context
        self.page = page
        self.collector = collector
        self.logged_in = False

    def hud_beat(self, step):
        self.page.evaluate(HUD_BEAT, [self.alias, step])


class BrowserManager:
    def __init__(self, config, scenario_id, headless=None, slow_mo_ms=None, watchdog=None):
        self._config = config
        self._scenario_id = scenario_id
        self._headless = config.headless
        if headless is not None:
            self._headless = headless
        self._slow_mo = config.slow_mo_ms
        if slow_mo_ms is not None:
            self._slow_mo = slow_mo_ms
        self._watchdog = watchdog
        self._playwright = None
        self._browser = None
        self._contexts = {}
        self.external = ExternalRequests(config.allowed_hosts, config.external_requests)

    @property
    def headless(self):
        return self._headless

    def __enter__(self):
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(headless=self._headless, slow_mo=self._slow_mo)
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False

    def context_for(self, alias):
        if alias not in self._contexts:
            self._contexts[alias] = self._create(alias)
        return self._contexts[alias]

    def _hud_script(self):
        hud_config = {
            "scenario": self._scenario_id,
            "idleSeconds": self._config.watchdog_idle_seconds,
            "countdownSeconds": self._config.watchdog_countdown_seconds,
        }
        source = (RESOURCES / "hud.js").read_text(encoding="utf-8")
        return HUD_CONFIG_PREFIX % json.dumps(hud_config) + source

    def _device_options(self):
        """Opciones del contexto según el dispositivo: el celular es táctil, escala la imagen y se identifica como Android."""
        width, height = self._config.active_viewport
        options = {"viewport": {"width": width, "height": height}}
        if self._config.is_mobile:
            major_version = self._browser.version.split(".")[0]
            options["is_mobile"] = True
            options["has_touch"] = True
            options["device_scale_factor"] = constants.MOBILE_DEVICE_SCALE_FACTOR
            options["user_agent"] = constants.MOBILE_USER_AGENT % major_version
        else:
            options["device_scale_factor"] = self._config.desktop_scale_factor
        return options

    def _create(self, alias):
        context = self._browser.new_context(
            locale=self._config.locale,
            timezone_id=self._config.timezone,
            accept_downloads=True,
            ignore_https_errors=self._config.verifies_certificate == False,
            **self._device_options()
        )
        context.set_default_navigation_timeout(self._config.navigation_timeout_ms)
        context.set_default_timeout(self._config.idle_timeout_ms)
        context.route("**/*", self.external.handle)
        context.add_init_script(STYLE_SCRIPT % json.dumps(freeze_animations_css()))
        if self._config.filming:
            context.add_init_script(STYLE_SCRIPT % json.dumps(FILMABLE_SELECT_CSS))
        if self._config.show_hud:
            context.add_init_script(self._hud_script())
        self._config.application.prepare_context(context, self._config)
        context.tracing.start(screenshots=True, snapshots=True, sources=False)
        page = context.new_page()
        collector = EventCollector(alias, self.external)
        collector.attach(page)
        return ManagedContext(alias, context, page, collector)

    def all_events(self):
        events = []
        for managed in self._contexts.values():
            events.extend(managed.collector.findings_events())
        return sorted(events, key=lambda event: event["at"])

    def all_expected(self):
        """Respuestas HTTP que el escenario declaró esperadas (por ejemplo, el 404 de algo ya eliminado)."""
        expected = []
        for managed in self._contexts.values():
            for event in managed.collector.expected:
                if event["kind"] == "http":
                    expected.append(event)
        return sorted(expected, key=lambda event: event["at"])

    def discard_all(self):
        for managed in self._contexts.values():
            managed.collector.discard()

    def begin_cleanup(self):
        for managed in self._contexts.values():
            managed.collector.begin_cleanup()

    def end_cleanup(self):
        for managed in self._contexts.values():
            managed.collector.end_cleanup()

    def save_trace(self, alias, path):
        managed = self._contexts[alias]
        managed.context.tracing.stop(path=str(path))
        managed.context.tracing.start(screenshots=True, snapshots=True, sources=False)

    def is_alive(self):
        if self._browser is None:
            return False
        if self._watchdog is not None and self._watchdog.fired:
            return False
        return self._browser.is_connected()

    def close(self):
        """Cierra todo lo que siga abierto. Si el navegador ya murió (cierre por inactividad) solo detiene el driver."""
        if self.is_alive():
            for managed in self._contexts.values():
                managed.context.close()
            self._browser.close()
        self._contexts = {}
        self._browser = None
        if self._playwright is not None:
            self._playwright.stop()
            self._playwright = None
