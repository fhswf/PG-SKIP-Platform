"""Bounded TAR extraction sharing ZIP's portable-path and import budgets."""

import bz2
import gzip
import lzma
import shutil
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

from vision_workbench.core.errors import ImportValidationError
from vision_workbench.datasets.archive import (
    ArchiveEntry,
    ArchiveResult,
    _portable_parts,
    _register_path,
    extract_zip,
)
from vision_workbench.datasets.limits import ImportLimits
from vision_workbench.infrastructure.storage_budget import StorageBudget

_CHUNK = 64 * 1024
_METADATA_LIMIT = 16 * 1024**2
_TAR_SUFFIXES = (
    ".tar",
    ".tar.gz",
    ".tgz",
    ".tar.bz2",
    ".tbz2",
    ".tbz",
    ".tar.xz",
    ".txz",
)


ARCHIVE_SUFFIXES = (".zip", *_TAR_SUFFIXES)


def archive_kind(header: bytes, name: str = "") -> str | None:
    """Prefer content signatures; extensions only select useful invalid-archive errors."""
    if header.startswith((b"\x89PNG", b"\xff\xd8")):
        return None
    if header.startswith(b"PK"):
        return "zip"
    if header.startswith((b"\x1f\x8b", b"BZh", b"\xfd7zXZ\x00")):
        return "tar"
    if len(header) >= 512:
        try:
            tarfile.TarInfo.frombuf(header[:512], "utf-8", "surrogateescape")
        except tarfile.HeaderError:
            pass
        else:
            return "tar"
    lowered = name.lower()
    if lowered.endswith(_TAR_SUFFIXES):
        return "tar"
    return "zip" if lowered.endswith(".zip") else None


def _invalid(
    message="Das TAR-Archiv ist ungültig oder überschreitet die Importgrenzen.",
):
    return ImportValidationError(message)


class _MetadataReader:
    """Bound hidden PAX/GNU headers before tarfile allocates their payloads."""

    def __init__(self, reader, maximum):
        self.reader = reader
        self.maximum = maximum
        self.total = 0

    def read(self, length):
        if self.maximum is not None and (length < 0 or length > _METADATA_LIMIT):
            raise _invalid("TAR-Metadaten überschreiten das Größenlimit.")
        value = self.reader.read(length)
        self.total += len(value)
        if self.maximum is not None and self.total > self.maximum:
            raise _invalid("Zu viele TAR-Metadaten.")
        return value

    def __getattr__(self, name):
        return getattr(self.reader, name)


def _expanded_tar(source, directory, limits, storage_root):
    with source.open("rb") as stream:
        signature = stream.read(6)
    compressed = signature.startswith((b"\x1f\x8b", b"BZh", b"\xfd7zXZ\x00"))
    if not compressed:
        return source
    output = directory / "expanded.tar"
    maximum = (
        limits.max_total_bytes + _METADATA_LIMIT + limits.max_archive_entries * 1024
    )
    if storage_root is not None:
        maximum = min(maximum, StorageBudget(storage_root).report().free)
    maximum = min(maximum, max(source.stat().st_size, 1) * limits.max_compression_ratio)
    total = 0
    with output.open("xb") as writer:

        def write(block):
            nonlocal total
            total += len(block)
            if total > maximum:
                raise _invalid(
                    "TAR-Entpackung überschreitet Speicher- oder Kompressionsgrenzen."
                )
            if shutil.disk_usage(directory).free < len(block) + 256 * 1024**2:
                raise _invalid(
                    "Zu wenig freier Speicher zum Entpacken des TAR-Archivs."
                )
            writer.write(block)

        if signature.startswith(b"\xfd7zXZ\x00"):
            decoder = lzma.LZMADecompressor(
                format=lzma.FORMAT_XZ, memlimit=256 * 1024**2
            )
            with source.open("rb") as reader:
                while not decoder.eof:
                    raw = reader.read(_CHUNK) if decoder.needs_input else b""
                    if decoder.needs_input and not raw:
                        raise _invalid("Das TAR.XZ-Archiv ist unvollständig.")
                    write(decoder.decompress(raw, max_length=_CHUNK))
                if decoder.unused_data or reader.read(1):
                    raise _invalid("Zusätzliche XZ-Daten sind nicht erlaubt.")
        else:
            opener = gzip.open if signature.startswith(b"\x1f\x8b") else bz2.open
            with opener(source, "rb") as reader:
                while block := reader.read(_CHUNK):
                    write(block)
    return output


def extract_tar(source: Path, destination: Path, *, limits=None, storage_root=None):
    """Validate the whole inventory before copying only regular files into owned staging."""
    limits = limits or ImportLimits()
    source, destination = Path(source), Path(destination)
    created_root = None
    try:
        if destination.exists() or destination.is_symlink():
            raise _invalid("Das TAR-Zielverzeichnis muss neu sein.")
        with TemporaryDirectory(
            prefix="tar-read-", dir=destination.parent
        ) as temporary:
            expanded = _expanded_tar(source, Path(temporary), limits, storage_root)
            members, seen = [], {}
            total = file_count = 0
            with expanded.open("rb") as reader:
                metadata = _MetadataReader(
                    reader, _METADATA_LIMIT + limits.max_archive_entries * 1024
                )
                with tarfile.open(fileobj=metadata, mode="r:") as archive:
                    for index, member in enumerate(archive, start=1):
                        if index > limits.max_archive_entries:
                            raise _invalid("Zu viele TAR-Archiveinträge.")
                        name = member.name
                        while name.startswith("./"):
                            name = name[2:]
                        if member.isdir() and name in {"", "."}:
                            members.append((member, None))
                            continue
                        parts = _portable_parts(name)
                        if (
                            not (member.isdir() or member.isfile())
                            or member.sparse is not None
                        ):
                            raise _invalid(
                                "TAR-Links, Spezialdateien und Sparse-Dateien sind nicht erlaubt."
                            )
                        _register_path(parts, member.isdir(), seen)
                        if member.size < 0 or member.size > limits.max_file_bytes:
                            raise _invalid(
                                "Eine TAR-Datei überschreitet das Größenlimit."
                            )
                        if member.isdir() and member.size:
                            raise _invalid(
                                "TAR-Verzeichnisse dürfen keine Dateidaten enthalten."
                            )
                        if member.offset_data + member.size > expanded.stat().st_size:
                            raise _invalid("Das TAR-Archiv ist unvollständig.")
                        if member.isfile():
                            total += member.size
                            file_count += 1
                        if (
                            total > limits.max_total_bytes
                            or file_count > limits.max_files
                        ):
                            raise _invalid(
                                "Das TAR-Archiv überschreitet das Importbudget."
                            )
                        members.append((member, "/".join(parts)))
                    # TAR padding may be zero-filled; appended archives/data are not imported.
                    while block := reader.read(_CHUNK):
                        if any(block):
                            raise _invalid(
                                "Zusätzliche Daten hinter dem TAR-Archiv sind nicht erlaubt."
                            )
                    if storage_root is not None:
                        StorageBudget(storage_root).ensure(
                            total, purpose="das TAR-Entpacken"
                        )
                    if (
                        shutil.disk_usage(destination.parent).free
                        < total + 256 * 1024**2
                    ):
                        raise _invalid(
                            "Zu wenig freier Speicher zum Entpacken des TAR-Archivs."
                        )
                    destination.mkdir()
                    created_root = destination.resolve(strict=True)
                    entries = []
                    metadata.maximum = None
                    for member, name in members:
                        if name is None:
                            continue
                        target = destination.joinpath(*name.split("/"))
                        if member.isdir():
                            target.mkdir(parents=True, exist_ok=True)
                            continue
                        target.parent.mkdir(parents=True, exist_ok=True)
                        handle = archive.extractfile(member)
                        if handle is None:
                            raise _invalid()
                        with handle, target.open("xb") as writer:
                            remaining = member.size
                            while remaining:
                                block = handle.read(min(_CHUNK, remaining))
                                if not block:
                                    raise _invalid("Das TAR-Archiv ist unvollständig.")
                                writer.write(block)
                                remaining -= len(block)
                        entries.append(ArchiveEntry(name, target, member.size))
                    return ArchiveResult(tuple(entries), len(members), total)
    except (
        OSError,
        EOFError,
        ValueError,
        tarfile.TarError,
        lzma.LZMAError,
        RecursionError,
    ) as exc:
        if (
            created_root is not None
            and not destination.is_symlink()
            and destination.resolve() == created_root
        ):
            shutil.rmtree(destination)
        if isinstance(exc, ImportValidationError):
            if "ZIP-Archiv" in str(exc):
                raise _invalid(
                    "Unsicherer oder widersprüchlicher TAR-Dateipfad."
                ) from None
            raise
        raise _invalid() from None


def extract_archive(
    source,
    destination,
    *,
    limits=None,
    storage_root=None,
    allow_zip64_sizes=False,
    name="",
):
    with Path(source).open("rb") as stream:
        kind = archive_kind(stream.read(512), name)
    if kind == "tar":
        return extract_tar(
            source, destination, limits=limits, storage_root=storage_root
        )
    return extract_zip(
        source,
        destination,
        limits=limits,
        storage_root=storage_root,
        allow_zip64_sizes=allow_zip64_sizes,
    )
