from arturito import checks
from arturito.browser import EventCollector
from arturito.report import _event_lines, _server_cut_note, _third_party_lines


class FakePage:
    def __init__(self, url):
        self.url = url

    def on(self, event_name, handler):
        pass


class FakeExternal:
    def was_blocked(self, url):
        return False

    def is_external(self, url):
        return url.startswith("http://sitio/") == False


class FakeRequest:
    def __init__(self, url, is_navigation=False, failure=""):
        self.url = url
        self._is_navigation = is_navigation
        self.failure = failure

    def is_navigation_request(self):
        return self._is_navigation


class FakeResponse:
    def __init__(self, request, status):
        self.request = request
        self.url = request.url
        self.status = status
        self.status_text = "Error"


def collector_on(url):
    page = FakePage(url)
    collector = EventCollector("autor", FakeExternal())
    collector.attach(page)
    return collector, page


def test_a_late_response_is_attributed_to_the_page_that_requested_it():
    collector, page = collector_on("http://sitio/pagina-a")
    request = FakeRequest("http://sitio/recurso.js")
    collector._on_request(request)
    page.url = "http://sitio/pagina-b"
    collector._on_response(FakeResponse(request, 500))
    assert collector.events[0]["origin"] == "http://sitio/pagina-a"
    assert collector.events[0]["url"] == "http://sitio/recurso.js"


def test_a_navigation_is_its_own_origin():
    collector, page = collector_on("http://sitio/pagina-a")
    request = FakeRequest("http://sitio/inexistente", is_navigation=True)
    collector._on_request(request)
    collector._on_response(FakeResponse(request, 404))
    assert collector.events[0]["origin"] == "http://sitio/inexistente"


def test_the_report_names_the_origin_only_when_it_differs_from_the_url():
    other_origin = {"alias": "autor", "kind": "http", "message": "500 Error", "url": "http://sitio/r.js", "origin": "http://sitio/a"}
    same_origin = {"alias": "autor", "kind": "http", "message": "404 Error", "url": "http://sitio/x", "origin": "http://sitio/x"}
    lines = _event_lines([other_origin, same_origin])
    assert lines[0].endswith("(pedido desde http://sitio/a)")
    assert "pedido desde" not in lines[1]


def test_what_happens_while_preparing_is_not_a_finding():
    collector, page = collector_on("http://sitio/")
    collector._add("http", "404 Error", "http://sitio/previa", 404)
    collector.discard()
    collector._add("console", "falla real", "")
    kinds = [event["kind"] for event in collector.findings_events()]
    assert kinds == ["console"]
    assert len(collector.events) == 2


def test_what_happens_while_cleaning_is_not_a_finding_and_what_follows_is():
    collector, page = collector_on("http://sitio/")
    collector._add("console", "antes de limpiar", "")
    collector.begin_cleanup()
    collector._add("http", "404 Error", "http://sitio/borrado", 404)
    collector.end_cleanup()
    collector._add("console", "después de limpiar", "")
    messages = [event["message"] for event in collector.findings_events()]
    assert messages == ["antes de limpiar", "después de limpiar"]


def test_a_collector_created_during_the_cleanup_treats_everything_it_saw_as_cleanup():
    collector, page = collector_on("http://sitio/")
    collector._add("http", "404 Error", "http://sitio/borrado", 404)
    collector.end_cleanup()
    assert collector.findings_events() == []
    collector._add("console", "posterior", "")
    assert [event["message"] for event in collector.findings_events()] == ["posterior"]


def test_slow_action_adds_the_load_time_and_grades_the_severity():
    assert checks.slow_action_finding("goto x", 1000, navigation_ms=2000) is None
    moderate = checks.slow_action_finding("goto x", 1000, navigation_ms=2500)
    assert moderate.severity == checks.SEVERITY_LOW
    assert "carga 2500 ms" in moderate.evidence
    assert checks.slow_action_finding("goto x", 0, navigation_ms=10000).severity == checks.SEVERITY_LOW
    assert checks.slow_action_finding("goto x", 0, navigation_ms=10001).severity == checks.SEVERITY_MEDIUM


def failed_request_on(collector, url, failure):
    request = FakeRequest(url, failure=failure)
    collector._on_request(request)
    collector._on_request_failed(request)


def test_a_cut_own_resource_is_reported_once_as_a_server_problem():
    collector, page = collector_on("http://sitio/pagina-a")
    failed_request_on(collector, "http://sitio/js/script.js", "net::ERR_EMPTY_RESPONSE")
    collector._add("console", "Failed to load resource: net::ERR_EMPTY_RESPONSE", "http://sitio/js/script.js")
    findings = checks.analyze_observed_events(collector.events)
    assert [finding.kind for finding in findings] == ["servidor_corta_pedido"]
    assert findings[0].severity == checks.SEVERITY_LOW
    assert "http://sitio/js/script.js" in findings[0].evidence


def test_a_failed_third_party_resource_is_not_a_finding_of_the_site():
    collector, page = collector_on("http://sitio/pagina-a")
    failed_request_on(collector, "http://otro.org/lib.js", "net::ERR_EMPTY_RESPONSE")
    assert collector.events[0]["external"] == True
    assert checks.analyze_observed_events(collector.events) == []


def test_every_kind_of_third_party_event_is_left_out_of_the_findings():
    collector, page = collector_on("http://sitio/pagina-a")
    request = FakeRequest("http://otro.org/fuente.woff")
    collector._on_request(request)
    collector._on_response(FakeResponse(request, 404))
    collector._add("console", "Failed to load resource: the server responded with a status of 404", "http://otro.org/fuente.woff")
    assert checks.analyze_observed_events(collector.events) == []


def test_a_third_party_error_does_not_hide_the_errors_of_the_site():
    collector, page = collector_on("http://sitio/pagina-a")
    failed_request_on(collector, "http://otro.org/lib.js", "net::ERR_NAME_NOT_RESOLVED")
    collector._add("console", "boom", "http://sitio/js/app.js")
    findings = checks.analyze_observed_events(collector.events)
    assert [finding.kind for finding in findings] == ["error_consola"]


def test_events_of_the_site_and_of_the_pages_without_address_are_not_third_party():
    collector, page = collector_on("http://sitio/pagina-a")
    collector._add("pageerror", "x is not defined")
    collector._add("console", "boom", "http://sitio/js/app.js")
    assert [event["external"] for event in collector.events] == [False, False]


def test_the_report_lists_third_party_errors_apart_from_the_site_errors():
    collector, page = collector_on("http://sitio/pagina-a")
    failed_request_on(collector, "http://otro.org/lib.js", "net::ERR_NAME_NOT_RESOLVED")
    lines = "\n".join(_third_party_lines(collector.events))
    assert "Recursos de terceros con error" in lines
    assert "http://otro.org/lib.js" in lines


def test_the_report_has_no_third_party_section_without_third_party_errors():
    assert _third_party_lines([]) == []


def test_other_failures_of_own_resources_are_still_failed_requests():
    collector, page = collector_on("http://sitio/pagina-a")
    failed_request_on(collector, "http://sitio/js/script.js", "net::ERR_NAME_NOT_RESOLVED")
    findings = checks.analyze_observed_events(collector.events)
    assert [finding.kind for finding in findings] == ["request_fallido"]


def test_a_console_error_of_another_resource_is_kept():
    collector, page = collector_on("http://sitio/pagina-a")
    failed_request_on(collector, "http://sitio/js/script.js", "net::ERR_EMPTY_RESPONSE")
    collector._add("console", "Failed to load resource: net::ERR_EMPTY_RESPONSE", "http://sitio/css/otro.css")
    findings = checks.analyze_observed_events(collector.events)
    assert sorted(finding.kind for finding in findings) == ["error_consola", "servidor_corta_pedido"]


def test_the_report_warns_when_the_server_cut_requests():
    collector, page = collector_on("http://sitio/pagina-a")
    failed_request_on(collector, "http://sitio/js/script.js", "net::ERR_EMPTY_RESPONSE")
    note = "\n".join(_server_cut_note(collector.events))
    assert "http://sitio/js/script.js" in note
    assert "php -S" in note


def test_the_report_has_no_note_without_cut_requests():
    collector, page = collector_on("http://sitio/pagina-a")
    failed_request_on(collector, "http://sitio/js/script.js", "net::ERR_NAME_NOT_RESOLVED")
    assert _server_cut_note(collector.events) == []
