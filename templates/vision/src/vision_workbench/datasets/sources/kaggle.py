"""Strict Kaggle references and a disposable, time-limited download worker."""

import json
import os
import re
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Iterator
from urllib.parse import urlsplit

from vision_workbench.core.errors import ImportValidationError
from vision_workbench.infrastructure.processes import stop_process

_HANDLE = re.compile(
    r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}/[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}"
    r"(?:/versions/[1-9][0-9]{0,8})?",
    re.ASCII,
)
_REFERENCE_ERROR = "Bitte owner/dataset oder eine Kaggle-Dataset-URL ohne Zugangsdaten oder URL-Parameter angeben."
_DOWNLOAD_ERROR = (
    "Kaggle konnte den Datensatz nicht herunterladen. Bitte Dataset-Name, Zugriff "
    "und gegebenenfalls die Freigabe der Nutzungsbedingungen bei Kaggle prüfen. "
    "Für geschützte Datensätze muss der Betreiber KAGGLE_API_TOKEN bereitstellen."
)


def normalize_kaggle_reference(value: str) -> str:
    """Accept only dataset handles/URLs; reject credentials before launching the SDK."""
    if not isinstance(value, str) or len(value) > 512:
        raise ImportValidationError(_REFERENCE_ERROR)
    value = value.strip()
    if any(ord(character) < 33 for character in value):
        raise ImportValidationError(_REFERENCE_ERROR)
    if value.startswith("https://"):
        try:
            url = urlsplit(value)
            if (
                url.scheme != "https"
                or url.netloc not in {"www.kaggle.com", "kaggle.com"}
                or url.query
                or url.fragment
                or "?" in value
                or "#" in value
                or not url.path.startswith("/datasets/")
            ):
                raise ValueError
            value = url.path[len("/datasets/") :].removesuffix("/")
        except ValueError:
            raise ImportValidationError(_REFERENCE_ERROR) from None
    if not _HANDLE.fullmatch(value):
        raise ImportValidationError(_REFERENCE_ERROR)
    return value


@dataclass(frozen=True)
class KaggleArchive:
    """Temporary ZIP and resolved dataset version owned by the download context."""

    path: Path
    reference: str


@contextmanager
def download_kaggle_archive(
    reference: str, directory: Path, *, max_bytes: int, timeout: float = 1800
) -> Iterator[KaggleArchive]:
    """Run a bounded SDK child; expose its ZIP only until the import context exits."""
    handle = normalize_kaggle_reference(reference)
    # No UI values, credentials or URL parameters are passed to a shell.
    with TemporaryDirectory(prefix="kaggle-", dir=directory) as temporary:
        root = Path(temporary).resolve()
        allowed_env = {
            "PATH",
            "SystemRoot",
            "WINDIR",
            "COMSPEC",
            "PATHEXT",
            "TEMP",
            "TMP",
            "USERPROFILE",
            "HOMEDRIVE",
            "HOMEPATH",
            "HOME",
            "LANG",
            "LC_ALL",
            "SSL_CERT_FILE",
            "SSL_CERT_DIR",
            "REQUESTS_CA_BUNDLE",
        }
        allowed_env = {key.upper() for key in allowed_env}
        env = {
            key: value
            for key, value in os.environ.items()
            if key.upper() in allowed_env
        }
        token = os.environ.get("KAGGLE_API_TOKEN")
        if token:
            env["KAGGLE_API_TOKEN"] = token
        env.update(
            KAGGLE_CONFIG_DIR=str(root / "credentials"),
            KAGGLEHUB_CACHE=str(root / "cache"),
            DISABLE_KAGGLE_CACHE="true",
            DISABLE_COLAB_CACHE="true",
            KAGGLEHUB_VERBOSITY="error",
            PYTHONDONTWRITEBYTECODE="1",
        )
        command = [
            sys.executable,
            "-m",
            "vision_workbench.datasets.sources.kaggle_worker",
            handle,
            str(root),
            str(max_bytes),
        ]
        try:
            with subprocess.Popen(
                command,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                start_new_session=os.name != "nt",
            ) as process:
                try:
                    returncode = process.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    stop_process(process)
                    raise ImportValidationError(
                        "Der Kaggle-Download hat sein Zeitlimit überschritten."
                    ) from None
                except BaseException:
                    stop_process(process)
                    raise
            if returncode == 2:
                raise ImportValidationError(
                    f"Der Kaggle-Download überschreitet das Größenlimit ({max_bytes / 1024**3:g} GiB). Bitte ein kleineres Dataset wählen."
                )
            if returncode == 3:
                raise ImportValidationError(
                    "Zu wenig freier Speicher für den Kaggle-Download."
                )
            if returncode != 0:
                raise ImportValidationError(_DOWNLOAD_ERROR)
            archive = root / "dataset.zip"
            if (
                archive.is_symlink()
                or not archive.is_file()
                or archive.stat().st_size > max_bytes
            ):
                raise ImportValidationError(
                    "Kaggle hat kein zulässiges Dataset-Archiv geliefert."
                )
            report = root / "result.json"
            if report.stat().st_size > 1024:
                raise ImportValidationError(_DOWNLOAD_ERROR)
            resolved = normalize_kaggle_reference(
                json.loads(report.read_text(encoding="utf-8"))["reference"]
            )
            if resolved.split("/versions/")[0] != handle.split("/versions/")[0]:
                raise ImportValidationError(_DOWNLOAD_ERROR)
            if "/versions/" in handle and handle != resolved:
                raise ImportValidationError(_DOWNLOAD_ERROR)
            yield KaggleArchive(archive, resolved)
        except (OSError, KeyError, json.JSONDecodeError):
            raise ImportValidationError(_DOWNLOAD_ERROR) from None
