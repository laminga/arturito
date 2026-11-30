import pytest

from arturito import Screen
from arturito.config import Secret, load_config, normalize_address
from arturito.errors import ConfigError, GuardError
from arturito.guards import (
    DeletionGuard,
    OwnedEntity,
    check_host,
    is_reserved_email,
    name_has_prefix,
)
from conftest import ACCOUNTS, write_ini


def test_load_config_reads_values_and_hides_passwords(ini_path):
    config = load_config(ini_path)
    assert config.base_url == "http://localhost:8080"
    assert config.entity_prefix == "[Arturito]"
    assert config.address_prefix == "arturito"
    assert config.viewport == (1366, 900)
    assert config.account("autor").user == "arturito.autor@example.org"
    assert "clave-de-prueba" not in repr(config)
    assert "clave-de-prueba" not in str(config.account("autor"))
    assert config.account("autor").password.reveal() == "clave-de-prueba"


def test_browser_is_visible_by_default(workdir):
    path = write_ini(workdir, "http://localhost:8080")
    text = path.read_text(encoding="utf-8").replace("headless = true\n", "")
    path.write_text(text, encoding="utf-8")
    config = load_config(path)
    assert config.headless == False


def test_watchdog_defaults_and_overrides(workdir):
    default = load_config(write_ini(workdir, "http://localhost:8080"))
    assert default.watchdog_idle_seconds == 90
    assert default.watchdog_countdown_seconds == 30
    path = write_ini(
        workdir,
        "http://localhost:8080",
        extra_browser="watchdog_idle_seconds = 5\nwatchdog_countdown_seconds = 7",
    )
    custom = load_config(path)
    assert (custom.watchdog_idle_seconds, custom.watchdog_countdown_seconds) == (5, 7)


def test_a_filming_screen_overrides_the_device_and_hides_the_indicator(workdir):
    path = write_ini(workdir, "http://localhost:8080", extra_browser="device = mobile")
    config = load_config(path).for_screen(Screen(width=1440, height=810, scale=2))
    assert config.is_mobile == False
    assert config.active_viewport == (1440, 810)
    assert config.desktop_scale_factor == 2
    assert config.show_hud == False


def test_secret_never_shows_value():
    secret = Secret("abc")
    assert repr(secret) == "Secret(***)"
    assert str(secret) == "***"


def test_unknown_alias_gives_clear_message(ini_path):
    config = load_config(ini_path)
    with pytest.raises(ConfigError) as error:
        config.account("inexistente")
    assert "inexistente" in str(error.value)
    assert "autor" in str(error.value)


def test_accounts_must_be_email_addresses(workdir):
    accounts = {"autor": "sin_arroba"}
    path = write_ini(workdir, "http://localhost:8080", accounts=accounts)
    with pytest.raises(ConfigError) as error:
        load_config(path)
    assert "dirección de correo" in str(error.value)


def test_a_real_looking_account_is_accepted_by_config_because_the_server_decides(workdir):
    path = write_ini(workdir, "http://localhost:8080", accounts={"autor": "persona@gmail.com"})
    assert load_config(path).account("autor").user == "persona@gmail.com"


def test_at_least_one_account(workdir):
    path = write_ini(workdir, "http://localhost:8080", accounts={})
    with pytest.raises(ConfigError):
        load_config(path)


@pytest.mark.parametrize("prefix", ["[Arturito]/", "Arturito", "-arturito", ""])
def test_address_prefix_must_match_what_the_site_accepts(workdir, prefix):
    path = write_ini(workdir, "http://localhost:8080", address_prefix=prefix)
    with pytest.raises(ConfigError):
        load_config(path)


def test_legacy_uri_prefix_is_still_read(workdir):
    path = write_ini(workdir, "http://localhost:8080", address_prefix="x")
    text = path.read_text(encoding="utf-8").replace("address_prefix = x", "uri_prefix = viejo")
    path.write_text(text, encoding="utf-8")
    assert load_config(path).address_prefix == "viejo"


def test_entity_prefix_is_mandatory(workdir):
    path = write_ini(workdir, "http://localhost:8080", entity_prefix="")
    with pytest.raises(ConfigError):
        load_config(path)


def test_external_requests_mode_is_validated(workdir):
    path = write_ini(workdir, "http://localhost:8080", extra_browser="external_requests = quizas")
    with pytest.raises(ConfigError):
        load_config(path)


@pytest.mark.parametrize(
    "typed,expected",
    [
        ("Mi-Perfil_de.Prueba", "miperfilde.prueba"),
        ("  Perfil De Prueba 22 ", "perfil.de.prueba.22"),
        ("a..b", "a.b"),
        (".punta.", "punta"),
    ],
)
def test_normalize_address_imitates_the_site_field(typed, expected):
    assert normalize_address(typed) == expected


def test_address_for_joins_prefix_and_natural_key_like_the_site_stores_it(ini_path):
    config = load_config(ini_path)
    assert config.address_for("perfil_prueba_22") == "arturitoperfilprueba22"
    assert config.address_for("jornada_prueba_41") == "arturitojornadaprueba41"


@pytest.mark.parametrize(
    "address,expected",
    [
        ("arturito.ana@example.org", True),
        ("  Arturito.Ana@EXAMPLE.org ", True),
        ("ana@prueba.example.com", True),
        ("ana@test.invalid", True),
        ("ana@gmail.com", False),
        ("ana@aacademica.org", False),
        ("ana@example.org.ar", False),
        ("sin_arroba", False),
        ("", False),
    ],
)
def test_reserved_email_domains(address, expected):
    assert is_reserved_email(address) == expected


def test_host_guard_refuses_unlisted_hosts():
    check_host("http://localhost:8080", ("localhost",))
    with pytest.raises(GuardError):
        check_host("https://aacademica.org", ("localhost", "127.0.0.1"))


def test_name_prefix_check():
    assert name_has_prefix("[Arturito] Perfil", "[Arturito]")
    assert name_has_prefix("Perfil [Arturito]", "[Arturito]") == False


def make_guard(ini_path):
    return DeletionGuard(load_config(ini_path))


def test_deletion_guard_accepts_only_complete_matches(ini_path):
    guard = make_guard(ini_path)
    entity = OwnedEntity("perfil", "arturitoprueba1", "[Arturito] Perfil", "autor", "prueba_1")
    guard.check(entity)


@pytest.mark.parametrize(
    "uri,name,owner",
    [
        ("arturitoprueba1", "Perfil sin prefijo", "autor"),
        ("perfilreal", "[Arturito] Perfil", "autor"),
        ("arturitootraclave", "[Arturito] Perfil", "autor"),
        ("arturitoprueba1", "[Arturito] Perfil", "alguien_mas"),
    ],
)
def test_deletion_guard_rejects_any_missing_condition(ini_path, uri, name, owner):
    guard = make_guard(ini_path)
    with pytest.raises(GuardError):
        guard.check(OwnedEntity("perfil", uri, name, owner, "prueba_1"))


def test_duplicated_option_is_a_config_error(workdir):
    path = write_ini(workdir, "http://localhost:8080", extra_target="base_url = http://otro:1")
    with pytest.raises(ConfigError):
        load_config(path)


def test_two_accounts_are_available_in_the_shared_fixture(ini_path):
    config = load_config(ini_path)
    assert sorted(config.accounts) == sorted(ACCOUNTS)


def test_debug_requirement_defaults_to_any_and_rejects_unknown_values(tmp_path, workdir):
    from arturito.config import load_config
    from arturito.errors import ConfigError

    default = load_config(write_ini(workdir, "http://localhost:8080"))
    assert default.require_debug == "any"
    assert default.cleanup_after == True
    with pytest.raises(ConfigError):
        load_config(write_ini(workdir, "http://localhost:8080", extra_target="debug = quizas"))
    assert load_config(write_ini(workdir, "http://localhost:8080", extra_target="debug = off")).require_debug == "off"


def test_the_device_is_a_computer_by_default(ini_path):
    config = load_config(ini_path)
    assert config.device == "desktop"
    assert config.is_mobile == False
    assert config.active_viewport == (1366, 900)
    assert config.mobile_viewport == (390, 844)


def test_the_ini_can_choose_the_phone_and_its_screen(workdir):
    path = write_ini(workdir, "http://localhost:8080", extra_browser="device = mobile\nmobile_viewport = 360x800")
    config = load_config(path)
    assert config.is_mobile
    assert config.active_viewport == (360, 800)
    assert config.viewport == (1366, 900)


def test_an_unknown_device_is_refused(workdir):
    path = write_ini(workdir, "http://localhost:8080", extra_browser="device = tablet")
    with pytest.raises(ConfigError, match="device debe ser uno de desktop, mobile"):
        load_config(path)


def test_a_malformed_phone_screen_names_its_key(workdir):
    path = write_ini(workdir, "http://localhost:8080", extra_browser="mobile_viewport = 390")
    with pytest.raises(ConfigError, match="mobile_viewport"):
        load_config(path)
