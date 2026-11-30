"""Corridas completas del núcleo contra un sitio mínimo, con y sin adaptador."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import pytest

from arturito import cli, runtime
from arturito.application import Application, load_application
from arturito.errors import ConfigError
from conftest import ACCOUNTS, PASSWORD, write_ini

IDLE_BRIDGE = "<script>window.__arturito = {isIdle: () => true};</script>"
LOGIN_FORM = (
    '<form method="post" action="/ingresar">'
    '<input name="username" data-testid="campo.username" aria-label="Correo">'
    '<input name="password" type="password" data-testid="campo.password" aria-label="Clave">'
    '<button type="submit" data-testid="formulario.enviar">Ingresar</button></form>'
)


def page(body):
    return (
        '<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Maqueta</title>%s</head>'
        "<body><main>%s</main></body></html>" % (IDLE_BRIDGE, body)
    )


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        return

    def _send(self, body):
        data = page(body).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/ingresar"):
            self._send(LOGIN_FORM)
        else:
            body = '<h1 data-testid="inicio.titulo">Inicio</h1>'
            if "preparado=si" in self.headers.get("Cookie", ""):
                body += '<span data-testid="inicio.preparado">Preparado</span>'
            self._send(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        fields = parse_qs(self.rfile.read(length).decode("utf-8"))
        if fields.get("password") == [PASSWORD]:
            self._send('<span data-testid="menu.cuenta">Cuenta</span>')
        else:
            self._send(LOGIN_FORM)


@pytest.fixture
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield "http://127.0.0.1:%d" % server.server_address[1]
    server.shutdown()
    server.server_close()


def run(config_file, directory, name, body):
    script = directory / (name + ".py")
    script.write_text(body, encoding="utf-8")
    runtime.reset_for_tests()
    return cli.main(["--config", str(config_file), "run", str(script)])


def manifest_of(directory, scenario_id):
    runs = sorted((directory / "out" / scenario_id).iterdir())
    return json.loads((runs[-1] / "manifest.json").read_text(encoding="utf-8"))


ANONYMOUS_SCENARIO = """
from arturito import Scenario
sc = Scenario(id='visita_sin_cuenta', goal='Abrir el inicio sin sesión')
with sc.as_anonymous() as visitor:
    visitor.goto('inicio')
    visitor.expect_visible('inicio.titulo')
    visitor.snap('inicio', focus='dom')
sc.finish()
"""

LOGIN_SCENARIO = """
from arturito import Scenario
sc = Scenario(id='ingreso', goal='Ingresar con la cuenta de prueba', accounts=['autor'])
with sc.as_user('autor') as user:
    user.expect_visible('menu.cuenta')
sc.finish()
"""


def test_a_site_without_accounts_or_adapter_can_be_visited(workdir, site):
    config_file = write_ini(workdir, site, accounts={}, adapter=None)
    assert run(config_file, workdir, "anonimo", ANONYMOUS_SCENARIO) == 0
    assert manifest_of(workdir, "visita_sin_cuenta")["application"] == "la aplicación"


PREPARED_SCENARIO = """
from arturito import Scenario
sc = Scenario(id='visita_preparada', goal='Abrir el inicio con el navegador preparado')
with sc.as_anonymous() as visitor:
    visitor.goto('inicio')
    visitor.expect_visible('inicio.preparado')
sc.finish()
"""


def test_the_adapter_prepares_every_browser_context(workdir, site):
    config_file = write_ini(workdir, site)
    assert run(config_file, workdir, "preparada", PREPARED_SCENARIO) == 0


def test_the_adapter_defines_how_to_log_in(workdir, site):
    config_file = write_ini(workdir, site)
    assert run(config_file, workdir, "ingreso", LOGIN_SCENARIO) == 0
    manifest = manifest_of(workdir, "ingreso")
    assert manifest["application"] == "la maqueta"
    assert manifest["accounts"] == ["autor"]


def test_without_adapter_logging_in_fails_with_a_clear_message(workdir, site, capsys):
    config_file = write_ini(workdir, site, accounts=ACCOUNTS, adapter=None)
    assert run(config_file, workdir, "ingreso", LOGIN_SCENARIO) == 1
    assert "no define cómo ingresar" in capsys.readouterr().out


def test_doctor_checks_the_marker_the_adapter_expects(workdir, site):
    config_file = write_ini(workdir, site)
    assert cli.main(["--config", str(config_file), "doctor"]) == 0


def test_doctor_warns_before_running_when_the_site_does_not_report_its_debug_mode(workdir, site, capsys):
    config_file = write_ini(workdir, site, extra_target="debug = off")
    assert cli.main(["--config", str(config_file), "doctor"]) == 1
    assert "ponerla en «any»" in capsys.readouterr().out


def test_an_adapter_that_was_asked_for_and_is_missing_is_a_config_error(workdir):
    with pytest.raises(ConfigError):
        load_application(workdir / "no_existe", required=True)


def test_without_the_default_folder_the_base_application_rules(workdir):
    assert type(load_application(workdir / "adaptador")) is Application
