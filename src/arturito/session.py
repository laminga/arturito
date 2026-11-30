"""Acciones de alto nivel sobre la aplicación, siempre por la interfaz y con espera de idle determinística."""

import re
import time
from collections import Counter
from contextlib import contextmanager

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect as playwright_expect

from . import constants
from .checks import (
    CheckResult,
    Finding,
    SEVERITY_MEDIUM,
    analyze_observed_events,
    find_altered_input,
    find_hidden_errors,
    slow_action_finding,
)
from .errors import AssertionFailed, ArturitoError

EXPECT_TIMEOUT_MS = 10000
PAGE_FAILURES_SHOWN = 3
PAGE_FAILURE_MAX_CHARACTERS = 200
HUD_SUSPEND = "(isSuspended) => window.%s && window.%s.suspend(isSuspended)" % (constants.HUD_GLOBAL, constants.HUD_GLOBAL)
SELECTED_LABEL_SCRIPT = """
(element) => {
	if (element.selectedOptions.length == 0) {
		return '';
	}
	return element.selectedOptions[0].textContent.trim();
}
"""
COMPONENTS_READY_SCRIPT = """
async ([selector, timeoutMs]) => {
	const deadline = performance.now() + timeoutMs;
	while (document.querySelector(selector) !== null && performance.now() < deadline) {
		await new Promise((resolve) => setTimeout(resolve, 50));
	}
	return Array.from(document.querySelectorAll(selector)).map((element) => {
		const hooks = Array.from(element.attributes).map((attribute) => attribute.name).filter((name) => name.startsWith('data-'));
		return element.tagName.toLowerCase() + '[' + hooks.join(' ') + ']';
	});
}
"""
# Los fragmentos de la página que contienen un texto, para decir dónde está: el elemento más cercano que lo encierra.
TEXT_SNIPPETS_SCRIPT = """
([text, limit]) => {
	const found = [];
	const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
	while (walker.nextNode() && found.length < limit) {
		if (walker.currentNode.textContent.includes(text)) {
			const parent = walker.currentNode.parentElement;
			const container = parent.closest('a, h1, h2, h3, h4, li, p, td') || parent;
			const snippet = (container.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 120);
			if (found.includes(snippet) == false) {
				found.push(snippet);
			}
		}
	}
	return found;
}
"""
TEXT_SNIPPETS_SHOWN = 5
# Una acción que dispara un proceso asíncrono (subir archivos, leer una bibliografía) puede terminar recargando la página mientras
# el harness espera el reposo: Playwright informa que el contexto se destruyó o que la página nueva todavía no tiene `window.__arturito`.
NAVIGATION_RACE_MARKERS = ("Execution context was destroyed", "Cannot read properties of undefined", "Cannot read properties of null")
NAVIGATION_RETRIES = 8
NAVIGATION_RETRY_MS = 400
ERROR_MESSAGES_SCRIPT = """
([messageSelector, summarySelector]) => [...document.querySelectorAll(messageSelector)]
	.map((element) => ({
		text: (element.textContent || '').trim(),
		visible: element.getClientRects().length > 0 && getComputedStyle(element).visibility !== 'hidden',
		inSummary: element.closest(summarySelector) !== null,
	}))
	.filter((entry) => entry.text !== '')
"""


class RouteTable:
    def __init__(self, routes):
        self._routes = routes

    def resolve(self, key, params):
        if key not in self._routes:
            raise ArturitoError("Ruta desconocida '%s'. Rutas disponibles: %s." % (key, ", ".join(sorted(self._routes))))
        template = self._routes[key]
        try:
            return template.format(**params)
        except KeyError as error:
            raise ArturitoError(
                "La ruta '%s' (%s) necesita el parámetro %s." % (key, template, error)
            ) from error


def testid_selector(testid, element_id=None, key=None):
    selector = '[%s="%s"]' % (constants.TESTID_ATTRIBUTE, testid)
    if element_id is not None:
        selector += '[data-id="%s"]' % element_id
    if key is not None:
        selector += '[data-key="%s"]' % key
    return selector


class UserSession:
    """Verbos genéricos sobre la interfaz. Cada adaptador hereda y define el ingreso y los controles propios."""

    # Botón que envía un formulario: tras pulsarlo se revisan los mensajes de error. None: no se revisan.
    submit_testid = None
    error_message_selector = '.invalid-feedback, [id$="-error"], [role="alert"]'
    error_summary_selector = "[data-summary]"
    # Componentes que se arman con JavaScript y lo declaran marcando su elemento con `ready_mark_attribute`.
    components_with_ready_mark = ()
    ready_mark_attribute = "data-ready"
    # Campos que modifican lo tipeado por diseño: no se informan como defecto.
    fields_normalized_by_design = ()

    def __init__(self, managed, run):
        self._managed = managed
        self._run = run
        self.alias = managed.alias
        self.counters = Counter()
        managed.page.on("load", self._count_load)

    def _count_load(self, page):
        """Cuenta toda carga de página, también la que sigue a un clic o a un envío y no a un `goto`."""
        self.counters["loads"] += 1

    @property
    def page(self):
        return self._managed.page

    @property
    def _config(self):
        return self._run.config

    @property
    def _recorder(self):
        return self._run.recorder

    @property
    def account_email(self):
        """El correo de la cuenta con que opera esta sesión (para cargarla como autora, coordinadora, etc.)."""
        return self._config.account(self.alias).user

    def locator(self, testid, id=None, key=None, nth=None):
        locator = self.page.locator(testid_selector(testid, id, key))
        if nth is not None:
            return locator.nth(nth)
        return locator

    def _url(self, path):
        return self._config.base_url + path

    def _route_params(self, params):
        resolved = dict(params)
        if "key" in resolved:
            resolved["uri"] = self._config.address_for(resolved.pop("key"))
        if "uri" not in resolved and self._run.natural_key is not None:
            resolved["uri"] = self._config.address_for(self._run.natural_key)
        return resolved

    def wait_idle(self, reload_if_unarmed=False):
        """Con `reload_if_unarmed`, una página recién cargada cuyos componentes no se arman se recarga una vez antes de avisar."""
        started = time.monotonic()
        self._run.beat()
        self._wait_for_requests()
        pending = self._pending_components()
        if len(pending) > 0 and reload_if_unarmed:
            self._reload_unarmed_page(pending)
            pending = self._pending_components()
        if len(pending) > 0:
            self._warn_unarmed_components(pending)
        waited = int((time.monotonic() - started) * 1000)
        self.counters["wait_ms"] += waited
        self._run.observe_environment(self.page)
        return waited

    def _retrying_navigation(self, action):
        """Ejecuta una lectura de la página y, si la página navegó mientras tanto, espera a que cargue y la repite.

        Solo se reintenta ese error; cualquier otro, y el mismo si persiste tras NAVIGATION_RETRIES intentos, se informa."""
        last_error = None
        for attempt in range(NAVIGATION_RETRIES):
            try:
                return action()
            except PlaywrightError as error:
                if any(marker in str(error) for marker in NAVIGATION_RACE_MARKERS) == False:
                    raise
                last_error = error
                self.page.wait_for_load_state("load")
                self.page.wait_for_timeout(NAVIGATION_RETRY_MS)
        raise last_error

    def _wait_for_requests(self):
        self._retrying_navigation(lambda: self._wait_for_requests_once())

    def _wait_for_requests_once(self):
        self.page.wait_for_load_state("load")
        instrumented = self.page.evaluate("typeof window.%s !== 'undefined'" % constants.JS_GLOBAL)
        if instrumented:
            self.page.wait_for_function(
                "window.%s !== undefined && window.%s.isIdle()" % (constants.JS_GLOBAL, constants.JS_GLOBAL),
                timeout=self._config.idle_timeout_ms,
            )
        else:
            self._recorder.warn(
                "La página no expone window.%s: se espera networkidle y los data-testid no estarán. %s"
                % (constants.JS_GLOBAL, self._config.application.instrumentation_missing_causes)
            )
            self.page.wait_for_load_state("networkidle")

    def _pending_components(self):
        """La página puede estar quieta (sin pedidos pendientes) antes de que sus scripts terminen de armar los componentes."""
        if len(self.components_with_ready_mark) == 0:
            return []
        selector = ", ".join(
            "%s:not([%s])" % (component, self.ready_mark_attribute) for component in self.components_with_ready_mark
        )
        return self._retrying_navigation(
            lambda: self.page.evaluate(COMPONENTS_READY_SCRIPT, [selector, constants.COMPONENT_READY_TIMEOUT_MS])
        )

    def _page_failures_text(self):
        failures = self._managed.collector.failures_of_page(self.page.url)
        lines = ["%s: %s" % (event["kind"], event["message"][:PAGE_FAILURE_MAX_CHARACTERS]) for event in failures[:PAGE_FAILURES_SHOWN]]
        if len(lines) == 0:
            return "la página no registró errores de consola ni de red"
        return "; ".join(lines)

    def _reload_unarmed_page(self, pending):
        """Una persona recargaría una pantalla cuyos botones no aparecen: se deja como fricción y se prueba una vez más."""
        self._recorder.friction(
            self.alias,
            Finding(
                "componentes_sin_armar",
                SEVERITY_MEDIUM,
                "Al cargar la pantalla no se armaron sus componentes en %d ms (%s) y hubo que recargarla."
                % (constants.COMPONENT_READY_TIMEOUT_MS, ", ".join(pending)),
                self._page_failures_text(),
            ),
        )
        self.page.reload()
        self._wait_for_requests()

    def _warn_unarmed_components(self, pending):
        self._recorder.warn(
            "Componentes sin armar %d ms después de cargar %s: %s. Probablemente falló su script (%s)."
            % (constants.COMPONENT_READY_TIMEOUT_MS, self.page.url, ", ".join(pending), self._page_failures_text())
        )

    def _logged(self, text, navigation_ms=0, reload_if_unarmed=False):
        idle = self.wait_idle(reload_if_unarmed)
        self._recorder.action(self.alias, text, idle)
        self._run.beat()
        if self._config.show_hud:
            self._managed.hud_beat(text)
        slow = slow_action_finding(text, idle, navigation_ms)
        if slow is not None:
            self._recorder.friction(self.alias, slow)

    def note_friction(self, finding):
        """Un hallazgo de usabilidad detectado por el escenario (por ejemplo, un dato que se pierde al reintentar)."""
        self._recorder.friction(self.alias, finding)

    @contextmanager
    def task(self, name):
        """Mide el costo de una tarea de usuario: acciones, cargas de página, espera y tiempo."""
        before = Counter(self.counters)
        started = time.monotonic()
        completed = False
        try:
            yield
            completed = True
        finally:
            spent = Counter(self.counters)
            spent.subtract(before)
            self._recorder.task_cost(
                self.alias, name, dict(spent), round(time.monotonic() - started, 1), completed
            )

    def goto(self, route_key, expect_status=None, **params):
        """Navega a una ruta. `expect_status` declara el HTTP esperado (por ejemplo 404 al abrir lo ya eliminado)."""
        path = self._run.routes.resolve(route_key, self._route_params(params))
        self._navigate(path, "goto %s (%s)" % (route_key, path), expect_status)

    def probe_status(self, route_key, **params):
        """HTTP que devuelve una ruta, consultado con la sesión pero sin navegar: la pantalla visible no cambia
        (no aparece una página de error durante la preparación) y el pedido no figura entre los de la página."""
        path = self._run.routes.resolve(route_key, self._route_params(params))
        response = self._managed.context.request.get(self._url(path), fail_on_status_code=False, max_redirects=0)
        status = response.status
        response.dispose()
        return status

    def goto_public(self, route_key, expect_status=None, **params):
        self.goto(route_key, expect_status=expect_status, **params)

    def goto_url(self, path, expect_status=None):
        self._navigate(path, "goto %s" % path, expect_status)

    def goto_href(self, href, expect_status=None):
        """Navega a una dirección completa tomada de la propia página (por ejemplo, un enlace del menú)."""
        base = self._config.base_url
        if href.startswith(base) == False:
            raise ArturitoError("La dirección '%s' no pertenece al sitio bajo prueba (%s)." % (href, base))
        self._navigate(href[len(base):], "goto %s" % href[len(base):], expect_status)

    def _navigate(self, path, description, expect_status):
        started = time.monotonic()
        response = self.page.goto(self._url(path))
        navigation_ms = int((time.monotonic() - started) * 1000)
        self._logged(description, navigation_ms, reload_if_unarmed=True)
        if expect_status is not None:
            self._verify_expected_status(response, expect_status)

    def _verify_expected_status(self, response, expected):
        """El estado esperado deja de ser un hallazgo del informe, pero la corrida deja constancia de que se verificó."""
        actual = response.status
        self._managed.collector.consume_expected(response.url, expected)
        self._run_check(
            "expect_status",
            "la dirección respondió HTTP %d (se esperaba %d)" % (actual, expected),
            lambda: self._assert_equal(actual, expected),
        )

    @staticmethod
    def _assert_equal(actual, expected):
        if actual != expected:
            raise AssertionError("se obtuvo %s" % actual)

    def fill(self, testid, value, **target):
        locator = self.locator(testid, **target)
        locator.fill(value)
        self.counters["fills"] += 1
        self._logged("fill %s" % testid)
        stored = locator.input_value()
        altered = find_altered_input(testid, value, stored, self.fields_normalized_by_design)
        if altered is not None:
            self._recorder.friction(self.alias, altered)
        if testid in self.fields_normalized_by_design and stored != value:
            self._recorder.action(self.alias, "%s quedó «%s» tras normalizarse por diseño (se tipeó «%s»)" % (testid, stored, value))

    def fill_rich_text(self, testid, text, **target):
        """Escribe en un campo de texto con formato. El adaptador lo redefine si el sitio usa un editor enriquecido."""
        self.locator(testid, **target).fill(text)
        self.counters["fills"] += 1
        self._logged("fill %s (texto enriquecido)" % testid)

    def click(self, testid, **target):
        self.locator(testid, **target).click()
        self.counters["clicks"] += 1
        self._logged("click %s" % testid)
        if testid == self.submit_testid:
            self._inspect_validation_errors()

    def click_link(self, name, nth=0):
        """Sigue un enlace por su texto visible, como lo haría una persona. Para lo que no lleva `data-testid`."""
        link = self.page.get_by_role("link", name=name).nth(nth)
        link.click()
        self.counters["clicks"] += 1
        self._logged("click en el enlace «%s»" % name)

    def click_button(self, name, nth=0):
        """Pulsa un botón por su texto visible."""
        button = self.page.get_by_role("button", name=name).nth(nth)
        button.click()
        self.counters["clicks"] += 1
        self._logged("click en el botón «%s»" % name)

    def click_link_in(self, container_text, link_name):
        """Sigue el enlace `link_name` que está junto a `container_text` (p. ej. el título de un envío), no el primero de la página."""
        containers = self.page.locator("li, article, section, tr, div").filter(has_text=container_text)
        container = containers.filter(has=self.page.get_by_role("link", name=link_name)).last
        container.get_by_role("link", name=link_name).first.click()
        self.counters["clicks"] += 1
        self._logged("click en el enlace «%s» de «%s»" % (link_name, container_text))

    def fill_labeled(self, label, value):
        """Completa un campo por su rótulo accesible. Para lo que no lleva `data-testid` (p. ej. el buscador de las actas)."""
        self.page.get_by_label(label).fill(value)
        self.counters["fills"] += 1
        self._logged("fill «%s»" % label)

    def click_text(self, text, nth=0):
        """Pulsa un texto visible que no es enlace ni botón (p. ej. el título de un desplegable)."""
        self.page.get_by_text(text).nth(nth).click()
        self.counters["clicks"] += 1
        self._logged("click en el texto «%s»" % text)

    def _control_in_row(self, row_testid, row_text, control_testid, key):
        rows = self.locator(row_testid).filter(has_text=row_text)
        return rows.locator(testid_selector(control_testid, key=key)).first

    def check_in_row(self, row_testid, row_text, control_testid):
        """Marca el control de la fila de un listado cuyo texto contiene `row_text` (p. ej. el título de un envío)."""
        self._control_in_row(row_testid, row_text, control_testid, None).check()
        self.counters["clicks"] += 1
        self._logged("check %s en la fila «%s»" % (control_testid, row_text))

    def click_in_row(self, row_testid, row_text, control_testid, key=None):
        """Pulsa el control (p. ej. la acción «Rechazar») de la fila cuyo texto contiene `row_text`."""
        self._control_in_row(row_testid, row_text, control_testid, key).click()
        self.counters["clicks"] += 1
        self._logged("click %s en la fila «%s»" % (control_testid, row_text))

    def answer_dialog(self, button_name, text=""):
        """Responde un diálogo emergente: completa su campo de texto (si se indica) y pulsa el botón por su rótulo."""
        dialog = self.page.get_by_role("dialog")
        if text != "":
            dialog.locator("textarea, input[type=text]").first.fill(text)
        dialog.get_by_role("button", name=button_name, exact=True).click()
        self.counters["clicks"] += 1
        self._logged("click en «%s» del diálogo" % button_name)

    def count_links(self, name, exact=False):
        return self.page.get_by_role("link", name=name, exact=exact).count()

    def expect_link(self, name):
        self._run_check(
            "link_visible",
            "hay un enlace «%s» visible" % name,
            lambda: self._assert_equal(self.page.get_by_role("link", name=name).first.is_visible(), True),
        )

    def _inspect_validation_errors(self):
        messages = self._error_messages()
        for finding in find_hidden_errors(messages):
            self._recorder.friction(self.alias, finding)

    def select(self, testid, value=None, label=None, index=None, **target):
        """Elige una opción por valor, por rótulo o por posición (0 es la opción de aviso, p. ej. «Seleccionar…»)."""
        self.counters["selects"] += 1
        locator = self.locator(testid, **target)
        value_before = locator.input_value()
        if label is not None:
            locator.select_option(label=label)
            self._logged("select %s = «%s»" % (testid, label))
        elif index is not None:
            locator.select_option(index=index)
            self._logged("select %s = opción #%d" % (testid, index))
        else:
            locator.select_option(value)
            self._logged("select %s = %s" % (testid, value))
        if locator.input_value() == value_before:
            self._warn_no_effect("select", testid)

    def ensure_selected(self, testid, label, **target):
        """Deja elegida una opción. Sirve para preparar datos cuando la aplicación puede ofrecerla ya elegida: en ese caso no
        hace nada ni avisa, a diferencia de `select`, que lo marca como un paso que no verifica un cambio."""
        locator = self.locator(testid, **target)
        if locator.evaluate(SELECTED_LABEL_SCRIPT) != label:
            self.select(testid, label=label, **target)

    def ensure_checked(self, testid, **target):
        """Deja activo un control. Si la aplicación ya lo ofrece activo no hace nada ni avisa (ver `ensure_selected`)."""
        if self.locator(testid, **target).is_checked() == False:
            self.check(testid, was_checked=False, **target)

    def ensure_unchecked(self, testid, **target):
        """Deja inactivo un control. Si la aplicación ya lo ofrece inactivo no hace nada ni avisa (ver `ensure_selected`)."""
        if self.locator(testid, **target).is_checked():
            self.uncheck(testid, was_checked=True, **target)

    def check(self, testid, was_checked=None, **target):
        """Activa un control. `was_checked` declara el estado previo esperado (False: la acción debe producir un cambio)."""
        locator = self.locator(testid, **target)
        state_before = locator.is_checked()
        self._verify_precondition(testid, state_before, was_checked)
        locator.check()
        self.counters["clicks"] += 1
        self._logged("check %s" % testid)
        if state_before:
            self._warn_no_effect("check", testid)

    def uncheck(self, testid, was_checked=None, **target):
        """Desactiva un control. `was_checked` declara el estado previo esperado (True: la acción debe producir un cambio)."""
        locator = self.locator(testid, **target)
        state_before = locator.is_checked()
        self._verify_precondition(testid, state_before, was_checked)
        locator.uncheck()
        self.counters["clicks"] += 1
        self._logged("uncheck %s" % testid)
        if state_before == False:
            self._warn_no_effect("uncheck", testid)

    def _verify_precondition(self, testid, state_before, expected):
        if expected is not None:
            self._run_check(
                "precondicion",
                "%s estaba %s antes de la acción" % (testid, self._state_text(expected)),
                lambda: self._assert_equal(state_before, expected),
            )

    @staticmethod
    def _state_text(checked):
        if checked:
            return "activo"
        return "inactivo"

    def _warn_no_effect(self, action, testid):
        """Una acción que no cambia nada no prueba lo que el escenario cree probar: queda como aviso del informe."""
        self._recorder.warn(
            "%s %s no cambió nada (el control ya estaba en ese estado): el paso no verifica el cambio que describe."
            % (action, testid)
        )

    def upload(self, testid, files, **target):
        paths = [str(path) for path in files]
        self.locator(testid, **target).set_input_files(paths)
        self.counters["uploads"] += 1
        self._logged("upload %s (%d archivo/s)" % (testid, len(paths)))

    def selected_file_count(self, testid, **target):
        return self.locator(testid, **target).evaluate("element => element.files.length")

    def field_value(self, testid, **target):
        return self.locator(testid, **target).input_value()

    @property
    def is_mobile(self):
        """True si la corrida navega como un celular (`--device mobile` o `[browser] device = mobile`)."""
        return self._config.is_mobile

    def press(self, testid, key, **target):
        self.locator(testid, **target).press(key)
        self._logged("press %s %s" % (testid, key))

    def login(self, from_current_page=False):
        """Ingresa con la cuenta del alias. Con `from_current_page`, usa el formulario de ingreso que la página ya muestra (por
        ejemplo, el que aparece al pedir una pantalla sin sesión) en lugar de abrir el de ingreso, para verificar adónde vuelve."""
        if self._managed.logged_in:
            return
        account = self._config.account(self.alias)
        self._perform_login(account, from_current_page)
        self._managed.logged_in = True
        self._recorder.action(self.alias, "login como %s" % self.alias, self.wait_idle())
        self._after_login()

    def _perform_login(self, account, from_current_page):
        """Deja la sesión iniciada, o interrumpe. También debe negarse a operar con cuentas que no sean de prueba."""
        raise ArturitoError("El adaptador de %s no define cómo ingresar." % self._config.application.title)

    def _after_login(self):
        """Controles posteriores al ingreso que no lo invalidan (por ejemplo, avisos)."""

    def logout(self):
        self._managed.context.clear_cookies()
        self._managed.logged_in = False
        self._recorder.action(self.alias, "cierre de sesión (cookies descartadas)")

    def _error_messages(self):
        return self.page.evaluate(ERROR_MESSAGES_SCRIPT, [self.error_message_selector, self.error_summary_selector])

    def _visible_validation_messages(self):
        messages = self._error_messages()
        return [message["text"] for message in messages if message["visible"]]

    def _run_check(self, name, description, assertion):
        try:
            assertion()
        except AssertionError as error:
            first_line = str(error).strip().splitlines()[0]
            detail = "%s — %s" % (description, first_line)
            visible_errors = self._visible_validation_messages()
            if len(visible_errors) > 0:
                detail += ". Mensajes del sitio en pantalla: %s" % " | ".join(visible_errors)
            result = CheckResult(name, False, detail)
            self._recorder.check(result)
            raise AssertionFailed("%s: %s" % (name, result.detail)) from error
        self._recorder.check(CheckResult(name, True, description))

    def expect_visible(self, testid, **target):
        self._run_check(
            "expect_visible",
            "%s es visible" % testid,
            lambda: playwright_expect(self.locator(testid, **target).first).to_be_visible(timeout=EXPECT_TIMEOUT_MS),
        )

    def expect_absent(self, testid, **target):
        self._run_check(
            "expect_absent",
            "%s no está presente" % testid,
            lambda: playwright_expect(self.locator(testid, **target)).to_have_count(0, timeout=EXPECT_TIMEOUT_MS),
        )

    def expect_text(self, testid, text, exact=False, **target):
        locator = self.locator(testid, **target).first
        if exact:
            assertion = lambda: playwright_expect(locator).to_have_text(text, timeout=EXPECT_TIMEOUT_MS)
        else:
            assertion = lambda: playwright_expect(locator).to_contain_text(text, timeout=EXPECT_TIMEOUT_MS)
        self._run_check("expect_text", "%s contiene «%s»" % (testid, text), assertion)

    def expect_text_absent(self, text):
        """Nada de la página debe contener ese texto (por ejemplo, el prefijo de los datos de prueba)."""
        self._run_check(
            "expect_text_absent",
            "la página no contiene «%s»" % text,
            lambda: playwright_expect(self.page.locator("body")).not_to_contain_text(text, timeout=EXPECT_TIMEOUT_MS),
        )

    def warn_if_text_present(self, text, reason):
        """Deja un aviso en el informe, sin detener la corrida, si la página contiene el texto. Sirve para lo que puede
        estar por motivos ajenos al escenario (por ejemplo, datos de prueba que conservan otras corridas): el aviso dice dónde."""
        snippets = self.page.evaluate(TEXT_SNIPPETS_SCRIPT, [text, TEXT_SNIPPETS_SHOWN])
        if len(snippets) > 0:
            self._recorder.warn(
                "%s contiene «%s» (%s): %s." % (self.page.url, text, reason, "; ".join("«%s»" % snippet for snippet in snippets))
            )

    def expect_text_present(self, text):
        """Algo de la página debe contener ese texto (por ejemplo, un texto marcador cargado antes)."""
        self._run_check(
            "expect_text_present",
            "la página contiene «%s»" % text,
            lambda: playwright_expect(self.page.locator("body")).to_contain_text(text, timeout=EXPECT_TIMEOUT_MS),
        )

    def expect_checked(self, testid, checked, **target):
        """Estado de un interruptor o casilla. Tras recargar la página, prueba que el cambio se guardó."""
        locator = self.locator(testid, **target)
        if checked:
            assertion = lambda: playwright_expect(locator).to_be_checked(timeout=EXPECT_TIMEOUT_MS)
        else:
            assertion = lambda: playwright_expect(locator).not_to_be_checked(timeout=EXPECT_TIMEOUT_MS)
        self._run_check("expect_checked", "%s está %s" % (testid, self._state_text(checked)), assertion)

    def expect_value(self, testid, value, **target):
        """Valor actual de un campo o selector (el `value` de la opción elegida, no su texto). Tras recargar, prueba que se guardó."""
        locator = self.locator(testid, **target)
        self._run_check(
            "expect_value",
            "%s vale «%s»" % (testid, value),
            lambda: playwright_expect(locator).to_have_value(value, timeout=EXPECT_TIMEOUT_MS),
        )

    def expect_count(self, testid, count, **target):
        self._run_check(
            "expect_count",
            "%s aparece %d vez/veces" % (testid, count),
            lambda: playwright_expect(self.locator(testid, **target)).to_have_count(count, timeout=EXPECT_TIMEOUT_MS),
        )

    def expect_enabled(self, testid, **target):
        self._run_check(
            "expect_enabled",
            "%s está habilitado" % testid,
            lambda: playwright_expect(self.locator(testid, **target).first).to_be_enabled(timeout=EXPECT_TIMEOUT_MS),
        )

    def expect_disabled(self, testid, **target):
        self._run_check(
            "expect_disabled",
            "%s está deshabilitado" % testid,
            lambda: playwright_expect(self.locator(testid, **target).first).to_be_disabled(timeout=EXPECT_TIMEOUT_MS),
        )

    def expect_url(self, fragment):
        self._run_check(
            "expect_url",
            "la URL contiene «%s»" % fragment,
            lambda: playwright_expect(self.page).to_have_url(re.compile(re.escape(fragment)), timeout=EXPECT_TIMEOUT_MS),
        )

    def _pause_for_person(self, name):
        self.page.evaluate(HUD_SUSPEND, True)
        with self._run.watchdog.suspended():
            input("Captura '%s'. Presione Entrar para continuar... " % name)
        self.page.evaluate(HUD_SUSPEND, False)

    def snap(
        self,
        name,
        focus="dom",
        element=None,
        full_page=False,
        expect=(),
        must_not=(),
        watch=(),
        appraise=(),
        by_design=(),
        spec=(),
        mask=(),
        echo=(),
        assert_count=None,
        strict=False,
    ):
        if assert_count is not None:
            self.expect_count(assert_count[0], assert_count[1])
        self.wait_idle()
        element_selector = None
        if element is not None:
            element_selector = testid_selector(element)
        index = self._recorder.next_snapshot_index()
        self._run.require_environment_known()
        record = self._run.snapshots.take(
            self.page,
            index,
            name,
            focus,
            element_selector,
            full_page,
            list(mask),
            list(echo),
            debug_mode=self._run.debug_mode,
        )
        for probe in record.image_probes:
            self._managed.collector.record_image_failure(probe)
        events = self._managed.collector.drain()
        record.findings.extend(analyze_observed_events(events))
        self._run.register_spec_refs(spec)
        self._recorder.add_snapshot(record, self.alias, expect, must_not, watch, appraise, by_design, spec, events)
        self._recorder.info("captura %s (%s): %d hallazgo/s automáticos" % (record.name, focus, len(record.findings)))
        if self._run.pause_on_snap:
            self._pause_for_person(name)
        if strict and len(record.findings) > 0:
            raise AssertionFailed("strict=True: la captura '%s' tiene %d hallazgo/s." % (name, len(record.findings)))
        return record
