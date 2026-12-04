"""Lo común al borrado de lo creado por un escenario. El borrado en sí lo define cada adaptador."""

from .errors import ArturitoError


class DryRunCompleted(ArturitoError):
    """Con --dry-run-reset la corrida termina tras listar lo que se borraría."""
