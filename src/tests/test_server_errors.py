import os
import time

import pytest

from arturito import constants
from arturito.config import Account, Secret, load_config
from arturito.errors import ConfigError
from arturito.recorder import Recorder
from arturito.server_errors import ServerErrorLog, alias_of_user
from conftest import write_ini

SAMPLE_LINES = [
    "REQUEST",
    "=> DateTime: 2026-11-12@08.31.32",
    "=> User:        arturito.autor@example.org",
    "=> Url:         <a href='http://localhost:8000/evento?userMessage'>http://localhost:8000/evento?userMessage</a>",
    "=> Method:      GET",
    "===========================================",
    "ERROR",
    '=> Description: Unable to find template "adminFormPopup.html.twig" &amp; más',
    "=> File:        <a href='repath://C:\\sitio\\Twig.php@120'>C:\\sitio\\Twig.php:120</a>",
    "=> Context:",
    "    [password] => clave-secreta",
    "    [otro] => el valor clave-de-prueba aparece aquí",
]
SAMPLE_ERROR = "<br>\r\n".join(SAMPLE_LINES) + "<br>\r\n"


def errors_folder(storage):
    month = time.strftime("%Y-%m")
    folder = storage.joinpath(*constants.SERVER_ERROR_LOG_FOLDERS) / month
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def write_error(folder, name="2026-11-12@08.31.32.276-arturito.autor@example.org.txt", text=SAMPLE_ERROR):
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def test_without_a_storage_path_nothing_is_read():
    reading = ServerErrorLog(None).read()
    assert reading.configured == False
    assert reading.errors == ()


def test_an_error_written_during_the_run_is_read_with_its_fields(tmp_path):
    log = ServerErrorLog(tmp_path, secrets=["clave-de-prueba"])
    write_error(errors_folder(tmp_path))
    reading = log.read()
    assert len(reading.errors) == 1
    error = reading.errors[0]
    assert error.user == "arturito.autor@example.org"
    assert error.url == "http://localhost:8000/evento?userMessage"
    assert error.description == 'Unable to find template "adminFormPopup.html.twig" & más'
    assert error.source == "C:\\sitio\\Twig.php:120"
    assert "<a " not in error.text
    assert "<br>" not in error.text


def test_passwords_never_reach_the_text(tmp_path):
    log = ServerErrorLog(tmp_path, secrets=["clave-de-prueba"])
    write_error(errors_folder(tmp_path))
    text = log.read().errors[0].text
    assert "clave-secreta" not in text
    assert "[password] => [removido]" in text
    assert "clave-de-prueba" not in text


def test_an_error_older_than_the_run_is_ignored(tmp_path):
    folder = errors_folder(tmp_path)
    old = write_error(folder, name="vieja.txt")
    an_hour_ago = time.time() - 3600
    os.utime(old, (an_hour_ago, an_hour_ago))
    log = ServerErrorLog(tmp_path)
    write_error(folder, name="nueva.txt")
    names = []
    for error in log.read().errors:
        names.append(error.file_name)
    assert names == ["nueva.txt"]


def test_errors_written_during_the_cleanup_are_counted_but_not_listed(tmp_path):
    folder = errors_folder(tmp_path)
    log = ServerErrorLog(tmp_path)
    during = write_error(folder, name="durante.txt")
    after = write_error(folder, name="limpieza.txt")
    cleanup_started_at = time.time() + 5
    os.utime(during, (cleanup_started_at - 1, cleanup_started_at - 1))
    os.utime(after, (cleanup_started_at + 1, cleanup_started_at + 1))
    reading = log.read(cleanup_started_at)
    names = []
    for error in reading.errors:
        names.append(error.file_name)
    assert names == ["durante.txt"]
    assert reading.omitted_in_cleanup == 1


def test_a_month_folder_unrelated_to_the_run_is_not_read(tmp_path):
    folder = tmp_path.joinpath(*constants.SERVER_ERROR_LOG_FOLDERS) / "2020-01"
    folder.mkdir(parents=True)
    log = ServerErrorLog(tmp_path)
    write_error(folder)
    assert log.read().errors == ()


def test_a_missing_errors_folder_is_reported_as_not_found(tmp_path):
    reading = ServerErrorLog(tmp_path).read()
    assert reading.configured
    assert reading.folder_found == False
    assert reading.errors == ()


def test_the_account_alias_is_found_by_its_email_regardless_of_case():
    accounts = {"autor": Account("autor", "arturito.autor@example.org", Secret("x"))}
    assert alias_of_user(accounts, "Arturito.Autor@example.org") == "autor"
    assert alias_of_user(accounts, "otra@persona.org") == "otra@persona.org"
    assert alias_of_user(accounts, "") == "sin cuenta"


def test_the_step_in_course_is_the_first_one_that_finished_after_the_instant():
    recorder = Recorder(log=lambda text: None)
    recorder.action("autor", "primera")
    between = time.time()
    time.sleep(0.01)
    recorder.action("autor", "segunda")
    recorder.action("autor", "tercera")
    assert recorder.step_at(between) == 2
    assert recorder.step_at(time.time() + 10) == 3


def test_storage_path_is_resolved_from_the_ini_folder(workdir):
    storage = workdir / "storage"
    storage.mkdir()
    path = write_ini(workdir, "http://localhost:8080", extra_target="storage_path = storage")
    assert load_config(path).storage_path == storage.resolve()


def test_a_missing_storage_path_stops_the_run_at_the_configuration(workdir):
    path = write_ini(workdir, "http://localhost:8080", extra_target="storage_path = no_existe")
    with pytest.raises(ConfigError):
        load_config(path)


def test_the_storage_path_is_optional(workdir):
    path = write_ini(workdir, "http://localhost:8080")
    assert load_config(path).storage_path is None
