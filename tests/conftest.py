import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(TESTS))

ADAPTER = TESTS / "adaptador_de_prueba"
ACCOUNTS = {
    "autor": "arturito.autor@example.org",
    "visitante": "arturito.visitante@example.org",
}
PASSWORD = "clave-de-prueba"


def write_ini(
    directory,
    base_url,
    extra_target="",
    extra_browser="",
    accounts=None,
    hosts="localhost,127.0.0.1",
    entity_prefix="[Arturito]",
    address_prefix="arturito",
    adapter=ADAPTER,
):
    chosen = accounts
    if chosen is None:
        chosen = ACCOUNTS
    lines = []
    if adapter is not None:
        lines += ["[app]", "adapter = %s" % adapter]
    lines += [
        "[target]",
        "base_url = %s" % base_url,
        "allowed_hosts = %s" % hosts,
        "entity_prefix = %s   ; prefijo" % entity_prefix,
        "address_prefix = %s" % address_prefix,
        extra_target,
        "[browser]",
        "headless = true",
        "hud = false",
        extra_browser,
        "[accounts]",
    ]
    for alias, user in chosen.items():
        lines.append("%s = %s : %s" % (alias, user, PASSWORD))
    lines += ["[paths]", "datasets = %s" % (directory / "datasets"), "out = %s" % (directory / "out")]
    path = directory / "arturito.ini"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def workdir(tmp_path):
    return tmp_path


@pytest.fixture
def ini_path(workdir):
    return write_ini(workdir, "http://localhost:8080")
