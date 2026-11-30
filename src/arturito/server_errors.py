"""Errores que el sitio registra en su log mientras corre un escenario (<storage_path>/log/errors/<AAAA-MM>/).

Arturito corre con el modo debug apagado: lo que la persona ve es una pantalla de error genérica y el detalle técnico
queda únicamente en esos archivos. Leerlos permite atribuir cada error a la captura y a la cuenta en que ocurrió.
"""

import html
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import constants

ONE_DAY_SECONDS = 24 * 60 * 60
MONTH_FOLDER_FORMAT = "%Y-%m"
TAG_PATTERN = re.compile(r"<[^>]+>")
# Mismas claves que el sitio quita de los correos de error (Log::RemovePassword).
PASSWORD_LINE_PATTERN = re.compile(
    r"(\[(?:password|passwordi|pppassword|reg_password|reg_verification)\]\s*=>\s*).+", re.IGNORECASE
)
REDACTED = "[removido]"
SECRET_REPLACEMENT = "***"
MAX_DESCRIPTION_LENGTH = 400
ANONYMOUS_LABEL = "sin cuenta"


@dataclass(frozen=True)
class ServerError:
    file_name: str
    written_at: float
    user: str
    url: str
    description: str
    source: str
    text: str

    @property
    def summary(self):
        if self.description == "":
            return self.file_name
        return self.description

    @property
    def copy_path(self):
        return "%s/%s" % (constants.SERVER_ERROR_COPY_FOLDER, self.file_name)

    def to_dict(self, include_text=False):
        data = {
            "file": self.file_name,
            "written_at": self.written_at,
            "user": self.user,
            "url": self.url,
            "description": self.description,
            "source": self.source,
            "copy": self.copy_path,
        }
        if include_text:
            data["text"] = self.text
        return data


@dataclass(frozen=True)
class ServerErrorReading:
    configured: bool
    folder: object
    folder_found: bool
    errors: tuple
    omitted_in_cleanup: int

    def to_dict(self, include_text=False):
        folder_text = None
        if self.folder is not None:
            folder_text = str(self.folder)
        described = []
        for error in self.errors:
            described.append(error.to_dict(include_text))
        return {
            "configured": self.configured,
            "folder": folder_text,
            "folder_found": self.folder_found,
            "omitted_in_cleanup": self.omitted_in_cleanup,
            "errors": described,
        }


def alias_of_user(accounts, user):
    """Alias de la cuenta de prueba a la que pertenece el correo registrado por el sitio."""
    for alias, account in accounts.items():
        if account.user.lower() == user.lower():
            return alias
    if user == "":
        return ANONYMOUS_LABEL
    return user


def _plain_text(raw):
    """El sitio guarda el error como HTML: cada salto de línea lleva un <br> y los archivos y direcciones, un enlace."""
    without_breaks = raw.replace("<br>", "")
    without_tags = TAG_PATTERN.sub("", without_breaks)
    return html.unescape(without_tags).replace("\r\n", "\n")


def _field(text, name):
    pattern = re.compile(r"^=>\s*%s:\s*(.*)$" % re.escape(name), re.MULTILINE)
    match = pattern.search(text)
    if match is None:
        return ""
    return match.group(1).strip()


class ServerErrorLog:
    """Lee, al terminar la corrida, lo que el sitio registró desde que ella comenzó."""

    def __init__(self, storage_path, secrets=()):
        self.errors_folder = None
        if storage_path is not None:
            self.errors_folder = Path(storage_path).joinpath(*constants.SERVER_ERROR_LOG_FOLDERS)
        self._secrets = []
        for secret in secrets:
            if secret != "":
                self._secrets.append(secret)
        self.started_at = time.time()

    @property
    def configured(self):
        return self.errors_folder is not None

    def read(self, cleanup_started_at=None):
        """Errores posteriores al inicio. Los de la limpieza final no son parte de lo evaluado: solo se cuentan."""
        if self.configured == False:
            return ServerErrorReading(False, None, False, (), 0)
        errors = []
        omitted = 0
        for path in self._candidate_files(time.time()):
            written_at = path.stat().st_mtime
            if written_at >= self.started_at - constants.SERVER_ERROR_CLOCK_TOLERANCE_SECONDS:
                if cleanup_started_at is not None and written_at > cleanup_started_at:
                    omitted += 1
                else:
                    errors.append(self._parse(path, written_at))
        errors.sort(key=lambda error: error.written_at)
        return ServerErrorReading(True, self.errors_folder, self.errors_folder.is_dir(), tuple(errors), omitted)

    def _candidate_files(self, finished_at):
        files = []
        for name in self._month_folders(finished_at):
            folder = self.errors_folder / name
            if folder.is_dir():
                files.extend(sorted(folder.glob("*.txt")))
        return files

    def _month_folders(self, finished_at):
        """Carpetas mensuales posibles. El sitio nombra el mes con su hora de Argentina, que puede diferir de la local."""
        names = []
        for moment in (self.started_at - ONE_DAY_SECONDS, self.started_at, finished_at, finished_at + ONE_DAY_SECONDS):
            name = datetime.fromtimestamp(moment).strftime(MONTH_FOLDER_FORMAT)
            if name not in names:
                names.append(name)
        return names

    def _parse(self, path, written_at):
        # El archivo reproduce datos del pedido (direcciones, parámetros): puede traer bytes que no son UTF-8 válido.
        raw = path.read_text(encoding="utf-8", errors="replace")
        text = self._redact(_plain_text(raw))
        description = _field(text, "Description")
        return ServerError(
            file_name=path.name,
            written_at=written_at,
            user=_field(text, "User"),
            url=_field(text, "Url"),
            description=description[:MAX_DESCRIPTION_LENGTH],
            source=_field(text, "File"),
            text=text,
        )

    def _redact(self, text):
        hidden = PASSWORD_LINE_PATTERN.sub(r"\1" + REDACTED, text)
        for secret in self._secrets:
            hidden = hidden.replace(secret, SECRET_REPLACEMENT)
        return hidden
