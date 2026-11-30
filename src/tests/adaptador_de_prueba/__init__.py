"""Adaptador mínimo con que el núcleo se prueba a sí mismo, sin ninguna aplicación real."""

from arturito import Application, UserSession
from arturito.errors import SetupError


class TestSession(UserSession):
    submit_testid = "formulario.enviar"

    def _perform_login(self, account, from_current_page):
        if from_current_page == False:
            self.goto_url("/ingresar")
        self.locator("campo.username").fill(account.user)
        self.locator("campo.password").fill(account.password.reveal())
        self.locator("formulario.enviar").click()
        self.page.wait_for_load_state("load")
        if self.locator("menu.cuenta").count() == 0:
            raise SetupError("No se pudo ingresar con la cuenta '%s'." % self.alias)


class TestApplication(Application):
    title = "la maqueta"
    session_class = TestSession
    minimum_accounts = 1
    doctor_path = "/ingresar"
    doctor_expected_marker = 'data-testid="campo.username"'

    def prepare_context(self, context, config):
        context.add_cookies([{"name": "preparado", "value": "si", "url": config.base_url}])


APPLICATION = TestApplication()
