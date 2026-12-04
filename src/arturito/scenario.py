"""API declarativa del escenario."""

import re
from contextlib import contextmanager
from dataclasses import dataclass

from . import runtime
from .config import load_config
from .errors import ArturitoError, ConfigError, SetupError
from .fixtures import DryRunCompleted

ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
KEY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_]*$")
ANONYMOUS = "anonimo"


@dataclass(frozen=True)
class Screen:
    """Pantalla fija que exige un escenario que filma: tamaño en píxeles CSS y densidad de la imagen.

    Rige sobre la del .ini y la línea de comandos, y oculta el indicador de Arturito para que no salga en las imágenes.
    """

    width: int
    height: int
    scale: int = 1


class Scenario:
    """Un caso de uso recorrido con una o más cuentas, o sin sesión.

    El adaptador puede heredar para sumar datos propios: redefine `prepare_data`, `dataset_names` e `is_sensitive`.
    """

    def __init__(self, id, goal, accounts=(), spec_refs=(), natural_key=None, tags=(), screen=None):
        if ID_PATTERN.match(id) is None:
            raise ConfigError("El id del escenario debe ser snake_case funcional (se recibió '%s')." % id)
        if natural_key is not None and KEY_PATTERN.match(natural_key) is None:
            raise ConfigError("La clave natural solo admite minúsculas, dígitos y guion bajo ('%s')." % natural_key)
        self.id = id
        self.goal = goal
        self.accounts = list(accounts)
        self.spec_refs = list(spec_refs)
        self.natural_key = natural_key
        self.tags = list(tags)
        self.screen = screen
        self.finished = False
        self._preparation_failed = False
        self._owner = None
        self._entity_kind = None

        # Antes de abrir la corrida: un escenario omitido no deja carpeta de salida.
        options = runtime.current_options()
        self.prepare_data(load_config(options.config_path), options)
        self._run = runtime.start_run(self)
        self._run.register_spec_refs(self.spec_refs)
        self._validate_accounts()

    def prepare_data(self, config, options):
        """Carga los datos que necesita el escenario. Sin datos propios no hace nada."""

    def dataset_names(self):
        return []

    def is_sensitive(self):
        """True: la corrida contiene datos reales y no se empaqueta para el evaluador."""
        return False

    def _validate_accounts(self):
        for alias in self.accounts:
            self._run.config.account(alias)

    @property
    def config(self):
        return self._run.config

    @property
    def uri(self):
        return self._run.config.address_for(self.natural_key)

    def display_name(self, base):
        return "%s %s" % (self._run.config.entity_prefix, base)

    @contextmanager
    def setup(self):
        """Precondiciones: la evidencia no es obligatoria y pueden usarse atajos legítimos de la aplicación."""
        self._run.recorder.phase = "setup"
        try:
            yield self
        except ArturitoError:
            self._preparation_failed = True
            raise
        except Exception as error:
            self._preparation_failed = True
            raise SetupError("Falló la preparación del escenario: %s" % error) from error
        finally:
            self._run.recorder.phase = "act"
            self._run.discard_pending_events()

    def reset(self, owner=None, kind=None):
        """Borra lo previo de la clave natural con la cuenta propietaria. Si falla, el escenario no continúa."""
        if self.natural_key is None:
            raise SetupError("reset() necesita que el escenario declare natural_key.")
        self._owner = owner or self.accounts[0]
        self._entity_kind = kind
        self._delete_entity(self._owner)

    def _delete_entity(self, owner):
        with self.as_user(owner) as session:
            self._run.config.application.reset_entity(
                self._run, session, self._entity_kind, self.natural_key, owner
            )

    @contextmanager
    def as_user(self, alias, log_in=True):
        """Con `log_in=False` la sesión empieza sin ingresar: el escenario ingresa después con `login(from_current_page=True)`."""
        if alias not in self.accounts:
            raise ConfigError("El escenario '%s' no declaró el alias '%s' en accounts." % (self.id, alias))
        session = self._open_session(alias)
        if log_in:
            session.login()
        yield session

    @contextmanager
    def as_anonymous(self):
        yield self._open_session(ANONYMOUS)

    def _open_session(self, alias):
        managed = self._run.context_for(alias)
        return self._run.config.application.session_class(managed, self._run)

    def describe_starting_state(self, markdown):
        """Texto en Markdown con el estado de partida del caso (datos sembrados, roles, etapas): va al informe y al evaluador."""
        self._run.recorder.describe_starting_state(markdown)

    def set_now(self, moment):
        """Registra la fecha simulada en el informe; no la aplica al navegador ni al servidor."""
        self._run.simulated_now = moment
        self._run.recorder.setup_note("fecha simulada: %s" % moment)

    def finish(self):
        if self.finished:
            return
        self.finished = True
        if self._run.cleanup_after and self._manages_entity():
            self._cleanup()
        self._run.finish()

    def _manages_entity(self):
        """Solo un escenario con clave natural y cuenta propietaria crea algo que luego deba borrarse."""
        if self._run.config.application.manages_entities == False:
            return False
        return self.natural_key is not None and len(self.accounts) > 0

    def fail(self, error):
        if self.finished:
            return
        self.finished = True
        dry_run = isinstance(error, DryRunCompleted)
        if dry_run == False and self._left_half_built_by_failed_preparation():
            self._clean_up_half_built_entity()
        self._run.finish(failure=error, dry_run=dry_run)

    def _left_half_built_by_failed_preparation(self):
        """Si la preparación falla, lo creado hasta ahí quedó incompleto y no sirve para revisar nada: se borra.
        Una falla posterior al armado sí lo conserva, porque es lo que hay que mirar."""
        if self._preparation_failed == False or self._owner is None:
            return False
        return self._run.cleanup_after and self._manages_entity() and self._run.can_operate_browser()

    def _clean_up_half_built_entity(self):
        """La falla original es la que importa: si el borrado también falla, queda como aviso del informe y no la reemplaza."""
        try:
            self._cleanup()
        except Exception as cleanup_error:
            self._run.recorder.warn(
                "No se pudo borrar lo que dejó la preparación fallida (%s): %s. Se borrará al reiniciar el escenario."
                % (type(cleanup_error).__name__, cleanup_error)
            )

    def _cleanup(self):
        owner = self._owner or self.accounts[0]
        self._run.begin_cleanup()
        self._run.recorder.phase = "setup"
        self._delete_entity(owner)
        self._run.recorder.phase = "act"
        self._run.end_cleanup()

    @property
    def exit_code(self):
        return self._run.exit_code
