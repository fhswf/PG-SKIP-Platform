"""Anonymous, bounded Hub downloads using the existing credential-free transport."""

import json
import re
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Iterator
from urllib.parse import quote, urlsplit
from zipfile import ZIP_STORED, ZipFile

from vision_workbench.core.errors import ImportValidationError
from vision_workbench.datasets.limits import ImportLimits
from vision_workbench.datasets.tar_archive import ARCHIVE_SUFFIXES
from vision_workbench.infrastructure.http.download import HTTPSDownloader
from vision_workbench.infrastructure.http.transport import DownloadLimits

_HANDLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}/[A-Za-z0-9][A-Za-z0-9_.-]{0,95}")
_SHA = re.compile(r"[a-f0-9]{40}")
_SUFFIXES = {".jpg", ".jpeg", ".png", ".txt", ".yaml", ".yml", ".csv", ".zip"}
_ERROR = (
    "Hugging Face konnte den Datensatz nicht herunterladen. Bitte Dataset und "
    "Revision prüfen. Unterstützt werden nur öffentliche, frei zugängliche "
    "Datasets ohne Token; private oder zugangsbeschränkte Datasets sind ausgeschlossen."
)


def normalize_huggingface_reference(value: str) -> str:
    """Accept a dataset handle or its canonical Hub URL, never credentials."""
    message = "Bitte anbieter/dataset oder https://huggingface.co/datasets/anbieter/dataset angeben."
    if not isinstance(value, str) or len(value) > 512:
        raise ImportValidationError(message)
    value = value.strip()
    if value.startswith("https://"):
        try:
            url = urlsplit(value)
            if (
                url.netloc != "huggingface.co"
                or "?" in value
                or "#" in value
                or not url.path.startswith("/datasets/")
            ):
                raise ValueError
            value = url.path[len("/datasets/") :].removesuffix("/")
        except ValueError:
            raise ImportValidationError(message) from None
    if not _HANDLE.fullmatch(value) or ".." in value:
        raise ImportValidationError(message)
    return value


def _safe_path(value: str) -> str:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 1024
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
        or "\\" in value
        or ":" in value
        or any(part in {"", ".", ".."} for part in value.split("/"))
    ):
        raise ImportValidationError("Ungültiger Hugging-Face-Datei- oder Ordnerpfad.")
    return value


@dataclass(frozen=True)
class HuggingFaceArchive:
    path: Path
    reference: str


@contextmanager
def download_huggingface_archive(
    reference: str,
    directory: Path,
    *,
    limits: ImportLimits,
    selection: str = "",
    revision: str = "main",
    timeout: float = 1800,
) -> Iterator[HuggingFaceArchive]:
    """Pin the Hub commit, select files and stage one ZIP without executing code."""
    handle = normalize_huggingface_reference(reference)
    selection = selection.strip().removesuffix("/")
    if selection:
        _safe_path(selection)
    if not isinstance(revision, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", revision
    ):
        raise ImportValidationError(
            "Bitte einen Branch, Tag oder Commit als Revision angeben."
        )
    end = monotonic() + timeout

    def open_download(url, maximum):
        remaining = end - monotonic()
        if remaining <= 0:
            raise ImportValidationError(
                "Der Hugging-Face-Download hat sein Zeitlimit überschritten."
            )
        transport = HTTPSDownloader(
            limits=replace(DownloadLimits(), total_timeout=remaining)
        )
        return transport.open(url, max_bytes=maximum)

    try:
        metadata = bytearray()
        with open_download(
            f"https://huggingface.co/api/datasets/{handle}/revision/{quote(revision, safe='')}",
            2 * 1024 * 1024,
        ) as stream:
            while block := stream.read(64 * 1024):
                metadata.extend(block)
        info = json.loads(metadata)
        sha = info["sha"]
        if not isinstance(sha, str) or not _SHA.fullmatch(sha):
            raise ImportValidationError(_ERROR)
        if info.get("private") or info.get("gated"):
            raise ImportValidationError(_ERROR)
        siblings = info["siblings"]
        if not isinstance(siblings, list) or len(siblings) > limits.max_archive_entries:
            raise ImportValidationError(
                "Das Dataset enthält zu viele Dateien; bitte ein kleineres Dataset wählen."
            )
        # Unselected files never become filesystem paths or download URLs.
        # Validate metadata types globally, but portable paths only for imports.
        names = [entry["rfilename"] for entry in siblings]
        if any(not isinstance(name, str) for name in names):
            raise ImportValidationError(_ERROR)
        selected = [
            _safe_path(name)
            for name in names
            if (not selection or name == selection or name.startswith(selection + "/"))
            and (
                PurePosixPath(name).suffix.lower() in _SUFFIXES
                or name.lower().endswith(ARCHIVE_SUFFIXES)
            )
        ]
        if len(set(selected)) != len(selected):
            raise ImportValidationError(_ERROR)
        images = [
            name
            for name in selected
            if PurePosixPath(name).suffix.lower() in {".png", ".jpg", ".jpeg"}
        ]
        archives = [
            name for name in selected if name.lower().endswith(ARCHIVE_SUFFIXES)
        ]
        if archives and (len(archives) != 1 or images):
            raise ImportValidationError(
                "Bitte eine einzelne ZIP- oder TAR-Datei oder einen Bildordner auswählen."
            )
        if not archives and not images:
            raise ImportValidationError(
                "Keine JPEG-/PNG-Bilder oder ZIP-/TAR-Datei gefunden. Parquet und andere Dataset-Formate werden noch nicht unterstützt."
            )
        if len(images) > limits.max_files:
            raise ImportValidationError(
                "Zu viele Bilder; bitte einen kleineren Ordner oder Split auswählen."
            )
        with TemporaryDirectory(prefix="huggingface-", dir=directory) as temporary:
            archive_path = Path(temporary) / "dataset.zip"
            total = 0

            def copy_file(name, destination):
                nonlocal total
                maximum = limits.max_upload_bytes - total
                if not archives:
                    maximum = min(maximum, limits.max_file_bytes)
                if maximum <= 0:
                    raise ImportValidationError(
                        "Der Hugging-Face-Download überschreitet das Größenlimit."
                    )
                with open_download(
                    f"https://huggingface.co/datasets/{handle}/resolve/{sha}/{quote(name, safe='/')}",
                    maximum,
                ) as stream:
                    while block := stream.read(64 * 1024):
                        total += len(block)
                        destination.write(block)

            if archives:
                with archive_path.open("wb") as output:
                    copy_file(archives[0], output)
            else:
                with ZipFile(archive_path, "w", compression=ZIP_STORED) as archive:
                    for name in selected:
                        with archive.open(name, "w", force_zip64=True) as output:
                            copy_file(name, output)
                        if archive_path.stat().st_size > limits.max_upload_bytes:
                            raise ImportValidationError(
                                "Das Dataset-Archiv überschreitet das Größenlimit."
                            )
            if archive_path.stat().st_size > limits.max_upload_bytes:
                raise ImportValidationError(
                    "Das Dataset-Archiv überschreitet das Größenlimit."
                )
            resolved = f"https://huggingface.co/datasets/{handle}/tree/{sha}"
            if selection:
                resolved += f" · Auswahl: {selection}"
            yield HuggingFaceArchive(archive_path, resolved)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        if isinstance(exc, ImportValidationError):
            raise
        raise ImportValidationError(_ERROR) from None
