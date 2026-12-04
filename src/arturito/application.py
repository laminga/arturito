"""Contrato entre el núcleo y la aplicación que se prueba.

Cada repositorio tiene su carpeta adaptadora (por omisión «adaptador», junto a arturito.ini) que expone `APPLICATION`:
una instancia de una subclase de `Application`. El núcleo no conoce pantallas, rutas ni textos de ningún sitio.
"""

import importlib
import sys
from pathlib import Path

import yaml

from . import constants
from .errors import ArturitoError, ConfigError
from .session import UserSession


class Application:
    """Valores por omisión: un sitio sin cuentas, sin pautas y sin instrumentación propia."""

    title = "la aplicación"
    session_class = UserSession
    minimum_accounts = 0
    default_specs_dir = "pautas"
    routes_file = None
    spec_map_file = None
    spec_glossary_references = ()
    # Prefijos de atributos que indican que un enlace sin destino tiene comportamiento (además de aria-*).
    behavior_attribute_prefixes = ()
    # Ruta que `doctor` abre y texto que debe encontrar en ella para dar por activa la instrumentación.
    doctor_path = "/"
    doctor_expected_marker = None
    doctor_spec_reference = None
    instrumentation_missing_causes = "Revise que la instancia tenga activa la instrumentación para pruebas."
    # False: Arturito no crea nada en el sitio y por lo tanto no hay qué borrar al terminar un escenario.
    manages_entities = False

    def read_settings(self, parser, root_dir):
        """Ajustes propios de arturito.ini; quedan disponibles en `config.extra`."""
        return {}

    def secret_values(self, config):
        """Valores, además de las contraseñas y la clave de entorno, que no deben llegar a un informe."""
        return []

    def routes(self):
        routes = {"inicio": "/"}
        if self.routes_file is not None:
            routes.update(yaml.safe_load(Path(self.routes_file).read_text(encoding="utf-8")))
        return routes

    def spec_map(self):
        if self.spec_map_file is None:
            return {}
        return yaml.safe_load(Path(self.spec_map_file).read_text(encoding="utf-8"))

    def prepare_context(self, context, config):
        """Se llama con cada contexto de Playwright nuevo, antes de abrir la página: cookies o scripts iniciales."""

    def reset_entity(self, run, session, kind, natural_key, owner_alias):
        raise ArturitoError("El adaptador de %s no define cómo borrar lo que crea un escenario." % self.title)

    def add_run_arguments(self, run_parser):
        """Opciones propias de `run`. Devuelve los pares (opción, atributo) que se pasan a cada proceso hijo."""
        return []

    def add_commands(self, commands):
        """Comandos propios de la línea de comandos. Devuelve {nombre: función(arguments)}."""
        return {}

    def doctor_lines(self, config):
        """Renglones adicionales del informe de `doctor`."""
        return []


def load_application(adapter_dir, required=False):
    """Importa el adaptador de esa carpeta. Sin carpeta, y si no se la exigió, rige `Application`."""
    folder = Path(adapter_dir).resolve()
    if (folder / "__init__.py").exists() == False:
        if required:
            raise ConfigError("No se encontró el adaptador en %s (falta __init__.py)." % folder)
        return Application()
    parent = str(folder.parent)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    module = importlib.import_module(folder.name)
    loaded_from = Path(module.__file__).resolve().parent
    if loaded_from != folder:
        raise ConfigError(
            "Ya hay un módulo «%s» cargado desde %s: no se puede cargar el de %s." % (folder.name, loaded_from, folder)
        )
    if hasattr(module, "APPLICATION") == False:
        raise ConfigError("El adaptador %s no define APPLICATION." % folder)
    return module.APPLICATION


def adapter_dir_from_ini(parser, root_dir):
    """Devuelve (carpeta, obligatoria): [app] adapter es relativa a la carpeta de arturito.ini."""
    if parser.has_option("app", "adapter"):
        return Path(root_dir) / parser.get("app", "adapter").strip(), True
    return Path(root_dir) / constants.DEFAULT_ADAPTER_FOLDER, False
