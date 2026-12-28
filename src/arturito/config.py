"""Lectura de arturito.ini y validaciones que impiden ejecutar en condiciones inseguras."""

import configparser
import dataclasses
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from . import constants
from .application import adapter_dir_from_ini, load_application
from .errors import ConfigError

ADDRESS_PREFIX_PATTERN = re.compile(r"^[a-z0-9][a-z0-9.]*$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
EXTERNAL_REQUEST_MODES = ("allow", "block")


def normalize_address(text):
    """Forma de dirección pública que admite cualquier sitio: solo a-z, 0-9 y punto."""
    lowered = text.strip().lower().replace(" ", ".")
    kept = re.sub(r"[^a-z0-9.]", "", lowered)
    collapsed = re.sub(r"\.{2,}", ".", kept)
    return collapsed.strip(".")


class Secret:
    """Valor que nunca se muestra en registros, reportes ni representaciones."""

    def __init__(self, value):
        self._value = value

    def reveal(self):
        return self._value

    def __repr__(self):
        return "Secret(***)"

    def __str__(self):
        return "***"

    def __bool__(self):
        return bool(self._value)


@dataclass(frozen=True)
class Account:
    alias: str
    user: str
    password: Secret


@dataclass(frozen=True)
class ArturitoConfig:
    base_url: str
    allowed_hosts: tuple
    entity_prefix: str
    address_prefix: str
    environment_key: Secret
    headless: bool
    slow_mo_ms: int
    viewport: tuple
    mobile_viewport: tuple
    locale: str
    timezone: str
    accounts: dict
    application: object
    specs_dir: Path
    datasets_dir: Path
    out_dir: Path
    root_dir: Path
    idle_timeout_ms: int = constants.DEFAULT_IDLE_TIMEOUT_MS
    navigation_timeout_ms: int = constants.DEFAULT_NAVIGATION_TIMEOUT_MS
    watchdog_idle_seconds: int = constants.DEFAULT_WATCHDOG_IDLE_SECONDS
    watchdog_countdown_seconds: int = constants.DEFAULT_WATCHDOG_COUNTDOWN_SECONDS
    show_hud: bool = True
    filming: bool = False
    external_requests: str = "allow"
    require_debug: str = constants.DEBUG_ANY
    cleanup_after: bool = True
    device: str = constants.DEVICE_DESKTOP
    storage_path: object = None
    desktop_scale_factor: int = 1
    extra: dict = field(default_factory=dict)

    @property
    def host(self):
        return urlparse(self.base_url).hostname

    @property
    def verifies_certificate(self):
        if self.host in constants.UNVERIFIED_CERTIFICATE_HOSTS:
            return False
        if self.host.startswith(constants.UNVERIFIED_CERTIFICATE_HOST_PREFIX):
            return False
        return True

    @property
    def is_mobile(self):
        return self.device == constants.DEVICE_MOBILE

    @property
    def active_viewport(self):
        """El tamaño de pantalla del dispositivo con que se corre."""
        if self.is_mobile:
            return self.mobile_viewport
        return self.viewport

    def for_screen(self, screen):
        """La misma configuración, navegando como computadora en la pantalla que pide un escenario."""
        return dataclasses.replace(
            self,
            device=constants.DEVICE_DESKTOP,
            viewport=(screen.width, screen.height),
            desktop_scale_factor=screen.scale,
            show_hud=False,
            filming=True,
        )

    def address_for(self, natural_key):
        """Dirección pública de una entidad de Arturito: prefijo + clave natural, tal como la guarda el sitio."""
        return normalize_address(self.address_prefix + natural_key)

    def account(self, alias):
        if alias not in self.accounts:
            known = ", ".join(sorted(self.accounts))
            raise ConfigError(
                "El alias de cuenta '%s' no figura en [accounts] de %s. Alias definidos: %s."
                % (alias, constants.INI_FILE_NAME, known)
            )
        return self.accounts[alias]


def _strip_inline_comment(value):
    if value.lstrip().startswith(";"):
        return ""
    position = value.find(" ;")
    if position >= 0:
        return value[:position].strip()
    return value.strip()


def read_value(parser, section, key, default=None):
    if parser.has_option(section, key) == False:
        return default
    return _strip_inline_comment(parser.get(section, key))


def read_secret(parser, section, key, default=""):
    """Sin recorte de comentarios: un « ;» puede formar parte de una contraseña."""
    if parser.has_option(section, key) == False:
        return default
    return parser.get(section, key).strip()


def _required(parser, section, key):
    value = read_value(parser, section, key)
    if value is None or value == "":
        raise ConfigError("Falta '%s' en la sección [%s] de %s." % (key, section, constants.INI_FILE_NAME))
    return value


def _parse_bool(text, name):
    lowered = text.strip().lower()
    if lowered in ("1", "true", "yes", "si", "sí"):
        return True
    if lowered in ("0", "false", "no"):
        return False
    raise ConfigError("El valor de '%s' debe ser true o false (se recibió '%s')." % (name, text))


def _parse_viewport(text, name="viewport"):
    match = re.match(r"^(\d+)\s*x\s*(\d+)$", text.strip())
    if match is None:
        raise ConfigError("El valor de '%s' debe tener la forma 1366x900 (se recibió '%s')." % (name, text))
    return (int(match.group(1)), int(match.group(2)))


def parse_device(text):
    """Valida el nombre de un dispositivo (el del .ini o el de la línea de comandos)."""
    if text not in constants.DEVICES:
        raise ConfigError("device debe ser uno de %s (se recibió '%s')." % (", ".join(constants.DEVICES), text))
    return text


def _parse_storage_path(parser, root):
    """Carpeta storage del sitio (Settings::storagePath). Sin valor, Arturito no lee el log de errores del servidor."""
    raw = read_value(parser, "target", "storage_path", "")
    if raw == "":
        return None
    path = (root / raw).resolve()
    if path.is_dir() == False:
        raise ConfigError(
            "storage_path (%s) no es una carpeta existente: debe apuntar a la carpeta storage del sitio (Settings::storagePath)."
            % path
        )
    return path


def _parse_accounts(parser, minimum_accounts):
    accounts = {}
    if parser.has_section("accounts") == False:
        if minimum_accounts > 0:
            raise ConfigError("Falta la sección [accounts] en %s." % constants.INI_FILE_NAME)
        return accounts
    for alias, raw in parser.items("accounts"):
        user, separator, password = raw.partition(":")
        if separator == "":
            raise ConfigError("La cuenta '%s' debe tener la forma usuario : contraseña." % alias)
        accounts[alias] = Account(alias=alias, user=user.strip(), password=Secret(password.strip()))
    return accounts


def validate_accounts(accounts, minimum_accounts):
    """Las cuentas deben tener la forma de un correo y contraseña. Que sean «de prueba» lo decide el adaptador al ingresar."""
    if len(accounts) < minimum_accounts:
        raise ConfigError(
            "Se necesitan al menos %d cuenta/s en [accounts] (hay %d)." % (minimum_accounts, len(accounts))
        )
    for account in accounts.values():
        if EMAIL_PATTERN.match(account.user) is None:
            raise ConfigError(
                "La cuenta '%s' (%s) debe ser una dirección de correo." % (account.alias, account.user)
            )
        if account.password.reveal() == "":
            raise ConfigError("La cuenta '%s' no tiene contraseña." % account.alias)


def validate_target(base_url, allowed_hosts, entity_prefix, address_prefix):
    parsed = urlparse(base_url)
    if parsed.scheme not in ("http", "https") or parsed.hostname is None:
        raise ConfigError("base_url inválida: '%s'." % base_url)
    if len(allowed_hosts) == 0:
        raise ConfigError("allowed_hosts no puede estar vacío.")
    if entity_prefix.strip() == "":
        raise ConfigError("entity_prefix es obligatorio: toda entidad creada debe llevarlo.")
    if ADDRESS_PREFIX_PATTERN.match(address_prefix) is None:
        raise ConfigError(
            "address_prefix inválido ('%s'): el sitio solo admite minúsculas, dígitos y punto en las direcciones."
            % address_prefix
        )


def load_config(path=None, root_dir=None):
    """Carga la configuración. Sin ruta, busca arturito.ini en el directorio indicado."""
    base = Path(root_dir or Path.cwd())
    ini_path = Path(path or base / constants.INI_FILE_NAME)
    if ini_path.exists() == False:
        raise ConfigError(
            "No se encontró %s. Copie %s.example y complételo." % (ini_path, constants.INI_FILE_NAME)
        )
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=None)
    parser.optionxform = str
    try:
        parser.read(ini_path, encoding="utf-8")
    except configparser.Error as error:
        raise ConfigError("El archivo %s es inválido: %s" % (ini_path, error)) from error
    return build_config(parser, ini_path.parent)


def build_config(parser, root_dir):
    base_url = _required(parser, "target", "base_url").rstrip("/")
    hosts = tuple(h.strip().lower() for h in _required(parser, "target", "allowed_hosts").split(",") if h.strip())
    entity_prefix = read_value(parser, "target", "entity_prefix", constants.DEFAULT_ENTITY_PREFIX)
    address_prefix = read_value(
        parser, "target", "address_prefix", read_value(parser, "target", "uri_prefix", constants.DEFAULT_ADDRESS_PREFIX)
    )
    validate_target(base_url, hosts, entity_prefix, address_prefix)
    external_requests = read_value(parser, "browser", "external_requests", "allow")
    if external_requests not in EXTERNAL_REQUEST_MODES:
        raise ConfigError(
            "external_requests debe ser uno de %s (se recibió '%s')." % (", ".join(EXTERNAL_REQUEST_MODES), external_requests)
        )

    require_debug = read_value(parser, "target", "debug", constants.DEBUG_ANY)
    if require_debug not in constants.DEBUG_REQUIREMENTS:
        raise ConfigError(
            "debug debe ser uno de %s (se recibió '%s')." % (", ".join(constants.DEBUG_REQUIREMENTS), require_debug)
        )

    root = Path(root_dir)
    adapter_dir, adapter_required = adapter_dir_from_ini(parser, root)
    application = load_application(adapter_dir, required=adapter_required)
    accounts = _parse_accounts(parser, application.minimum_accounts)
    validate_accounts(accounts, application.minimum_accounts)

    return ArturitoConfig(
        base_url=base_url,
        allowed_hosts=hosts,
        entity_prefix=entity_prefix,
        address_prefix=address_prefix,
        environment_key=Secret(read_value(parser, "target", "environment_key", "")),
        headless=_parse_bool(read_value(parser, "browser", "headless", "false"), "headless"),
        slow_mo_ms=int(read_value(parser, "browser", "slow_mo_ms", "0")),
        viewport=_parse_viewport(read_value(parser, "browser", "viewport", constants.DEFAULT_DESKTOP_VIEWPORT)),
        mobile_viewport=_parse_viewport(
            read_value(parser, "browser", "mobile_viewport", constants.DEFAULT_MOBILE_VIEWPORT), "mobile_viewport"
        ),
        locale=read_value(parser, "browser", "locale", "es-AR"),
        timezone=read_value(parser, "browser", "timezone", "America/Argentina/Buenos_Aires"),
        accounts=accounts,
        application=application,
        specs_dir=(root / read_value(parser, "specs", "dir", application.default_specs_dir)).resolve(),
        datasets_dir=(root / read_value(parser, "paths", "datasets", "datasets")).resolve(),
        out_dir=(root / read_value(parser, "paths", "out", "out")).resolve(),
        root_dir=root.resolve(),
        idle_timeout_ms=int(read_value(parser, "browser", "idle_timeout_ms", str(constants.DEFAULT_IDLE_TIMEOUT_MS))),
        navigation_timeout_ms=int(
            read_value(parser, "browser", "navigation_timeout_ms", str(constants.DEFAULT_NAVIGATION_TIMEOUT_MS))
        ),
        watchdog_idle_seconds=int(
            read_value(parser, "browser", "watchdog_idle_seconds", str(constants.DEFAULT_WATCHDOG_IDLE_SECONDS))
        ),
        watchdog_countdown_seconds=int(
            read_value(parser, "browser", "watchdog_countdown_seconds", str(constants.DEFAULT_WATCHDOG_COUNTDOWN_SECONDS))
        ),
        show_hud=_parse_bool(read_value(parser, "browser", "hud", "true"), "hud"),
        external_requests=external_requests,
        require_debug=require_debug,
        cleanup_after=_parse_bool(read_value(parser, "run", "cleanup", "true"), "cleanup"),
        device=parse_device(read_value(parser, "browser", "device", constants.DEVICE_DESKTOP)),
        storage_path=_parse_storage_path(parser, root),
        extra=application.read_settings(parser, root),
    )
