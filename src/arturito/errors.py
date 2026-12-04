"""Excepciones propias. Ninguna se descarta: todas interrumpen la ejecución del escenario."""


class ArturitoError(Exception):
    """Base de los errores de la herramienta."""


class ConfigError(ArturitoError):
    """La configuración es inválida o está incompleta."""


class GuardError(ArturitoError):
    """Una guarda de seguridad impidió la operación."""


class DatasetError(ArturitoError):
    """Un conjunto de datos es inválido, incompatible o no existe."""


class SpecRefError(ArturitoError):
    """Una referencia a la especificación funcional no se pudo resolver."""


class AssertionFailed(ArturitoError):
    """Falló una verificación mecánica del escenario."""


class SetupError(ArturitoError):
    """Falló una precondición del escenario (por ejemplo, el reset)."""


class ScenarioSkipped(ArturitoError):
    """El escenario no corresponde a este entorno y se omite con aviso."""
