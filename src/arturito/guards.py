"""Guardas de seguridad: ninguna operación destructiva se ejecuta sin cumplirlas todas."""

from dataclasses import dataclass
from urllib.parse import urlparse

from . import constants
from .errors import GuardError


def is_reserved_email(address):
    """Un correo de dominio reservado (RFC 2606) nunca llega a una persona real."""
    normalized = address.strip().lower()
    if "@" not in normalized:
        return False
    domain = normalized.rsplit("@", 1)[1]
    for reserved in constants.RESERVED_EMAIL_DOMAINS:
        if domain == reserved or domain.endswith("." + reserved):
            return True
    return False


def check_host(base_url, allowed_hosts):
    host = urlparse(base_url).hostname
    if host is None or host.lower() not in [h.lower() for h in allowed_hosts]:
        raise GuardError(
            "El host '%s' no está en allowed_hosts (%s). %s no se ejecuta contra ese destino."
            % (host, ", ".join(allowed_hosts), constants.NAME)
        )


def name_has_prefix(name, entity_prefix):
    return name.strip().startswith(entity_prefix)


@dataclass(frozen=True)
class OwnedEntity:
    """Lo que se sabe de una entidad antes de borrarla."""

    kind: str
    uri: str
    display_name: str
    owner_alias: str
    natural_key: str


class DeletionGuard:
    """Autoriza el borrado solo de entidades que son inequívocamente de Arturito."""

    def __init__(self, config):
        self._config = config

    def check(self, entity):
        problems = []
        if entity.owner_alias not in self._config.accounts:
            problems.append("el propietario '%s' no es una cuenta de prueba configurada" % entity.owner_alias)
        if name_has_prefix(entity.display_name, self._config.entity_prefix) == False:
            problems.append(
                "el nombre '%s' no comienza con '%s'" % (entity.display_name, self._config.entity_prefix)
            )
        expected_uri = self._config.address_for(entity.natural_key)
        if entity.uri != expected_uri:
            problems.append("la dirección '%s' no coincide con la clave natural (%s)" % (entity.uri, expected_uri))
        if len(problems) > 0:
            raise GuardError(
                "Se rechaza borrar %s '%s': %s." % (entity.kind, entity.uri, "; ".join(problems))
            )

    def describe(self, entity):
        return "%s '%s' (nombre '%s', cuenta %s)" % (
            entity.kind,
            entity.uri,
            entity.display_name,
            entity.owner_alias,
        )


def global_admin_warning(account_alias):
    return (
        "ADVERTENCIA: la cuenta '%s' tiene permisos de administración global en la instancia. "
        "Una cuenta de prueba no debería tenerlos." % account_alias
    )
