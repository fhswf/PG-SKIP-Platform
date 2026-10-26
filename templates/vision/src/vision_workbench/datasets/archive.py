"""Bounded ZIP extraction with portable names and complete staging cleanup.

Split ZIPs, extensible ZIP64 end records, metadata above 16 MiB, and member names
above 4096 encoded bytes are intentionally outside this import MVP. Portable
paths are limited to 32 components, 240 UTF-8 bytes per component, and 1024
UTF-8 bytes in total, also bounding the prefix collision registry. Only the
Kaggle adapter opts into ZIP64 member sizes, offsets and fixed end records
and all ordinary byte/count/CRC/path limits still apply.
"""

import shutil
import stat
import struct
import unicodedata
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from vision_workbench.core.errors import ImportValidationError
from vision_workbench.datasets.limits import ImportLimits
from vision_workbench.infrastructure.storage_budget import StorageBudget

_MAX_METADATA_BYTES = 16 * 1024 * 1024
_MAX_NAME_BYTES = 4096
_CHUNK_BYTES = 64 * 1024
_ALLOWED_FLAGS = 0x080E  # UTF-8, descriptor, and deflate compression options.
_RESERVED_NAMES = {"con", "prn", "aux", "nul", "conin$", "conout$"} | {
    f"{prefix}{digit}"
    for prefix in ("com", "lpt")
    for digit in "123456789\u00b9\u00b2\u00b3"
}


@dataclass(frozen=True)
class ArchiveEntry:
    """One safely extracted member inside an importer-owned staging directory."""

    relative_path: str
    path: Path
    size_bytes: int


@dataclass(frozen=True)
class ArchiveResult:
    """Validated ZIP inventory and expanded byte budget for the import preview."""

    entries: tuple[ArchiveEntry, ...]
    member_count: int
    total_bytes: int


@dataclass(frozen=True)
class _Member:
    info: zipfile.ZipInfo
    relative_path: str
    data_offset: int


def _invalid() -> ImportValidationError:
    return ImportValidationError(
        "Das ZIP-Archiv ist ungueltig oder ueberschreitet die Importgrenzen."
    )


def _read_exact(source: BinaryIO, length: int) -> bytes:
    value = source.read(length)
    if len(value) != length:
        raise _invalid()
    return value


def _zip_values(
    extra: bytes,
    compressed: int,
    expanded: int,
    local_offset: int | None,
    *,
    allow_zip64_sizes: bool,
) -> tuple[int, int, int | None]:
    offset = 0
    sizes = None
    while offset < len(extra):
        if len(extra) - offset < 4:
            raise _invalid()
        kind, size = struct.unpack_from("<HH", extra, offset)
        offset += 4
        if offset + size > len(extra):
            raise _invalid()
        if kind == 1:
            if not allow_zip64_sizes or sizes is not None:
                raise _invalid()
            sizes = extra[offset : offset + size]
        offset += size
    required = 8 * (
        (expanded == 0xFFFFFFFF)
        + (compressed == 0xFFFFFFFF)
        + (local_offset == 0xFFFFFFFF)
    )
    if sizes is not None and (not required or len(sizes) != required):
        raise _invalid()
    if required:
        if sizes is None:
            raise _invalid()
        position = 0
        if expanded == 0xFFFFFFFF:
            expanded = struct.unpack_from("<Q", sizes, position)[0]
            position += 8
        if compressed == 0xFFFFFFFF:
            compressed = struct.unpack_from("<Q", sizes, position)[0]
            position += 8
        if local_offset == 0xFFFFFFFF:
            local_offset = struct.unpack_from("<Q", sizes, position)[0]
    return compressed, expanded, local_offset


def _zip_sizes(
    extra: bytes, compressed: int, expanded: int, *, allow_zip64_sizes: bool
) -> tuple[int, int]:
    compressed, expanded, _ = _zip_values(
        extra, compressed, expanded, None, allow_zip64_sizes=allow_zip64_sizes
    )
    return compressed, expanded


def _central_directory_preflight(
    source: BinaryIO, limits: ImportLimits, *, allow_zip64_sizes: bool = False
) -> int:
    """Bound entry allocation before ZipFile builds its in-memory directory."""
    source.seek(0, 2)
    source_size = source.tell()
    if source_size > limits.max_upload_bytes or source_size < 22:
        raise _invalid()
    tail_size = min(source_size, 22 + 65535)
    source.seek(source_size - tail_size)
    tail = _read_exact(source, tail_size)
    marker = tail.rfind(b"PK\x05\x06")
    if marker < 0 or marker + 22 > len(tail):
        raise _invalid()
    fields = struct.unpack_from("<4s4H2LH", tail, marker)
    _, disk, directory_disk, disk_count, count, size, offset, comment_size = fields
    end_offset = source_size - tail_size + marker
    directory_end_offset = end_offset
    # Only the Kaggle adapter accepts the bounded, single-disk ZIP64 layout.
    if end_offset >= 20:
        source.seek(end_offset - 20)
        locator = _read_exact(source, 20)
        if locator[:4] == b"PK\x06\x07":
            if not allow_zip64_sizes:
                raise _invalid()
            _, locator_disk, record_offset, disks = struct.unpack("<4sLQL", locator)
            if locator_disk != 0 or disks != 1 or record_offset + 56 != end_offset - 20:
                raise _invalid()
            source.seek(record_offset)
            record = struct.unpack("<4sQ2H2L4Q", _read_exact(source, 56))
            (
                signature,
                length,
                _,
                version,
                zdisk,
                zdir,
                zcount_disk,
                zcount,
                zsize,
                zoffset,
            ) = record
            if (
                signature != b"PK\x06\x06"
                or length != 44
                or version > 45
                or zdisk != 0
                or zdir != 0
                or zcount_disk != zcount
                or disk_count not in (65535, zcount)
                or count not in (65535, zcount)
                or size not in (0xFFFFFFFF, zsize)
                or offset not in (0xFFFFFFFF, zoffset)
            ):
                raise _invalid()
            disk_count = count = zcount
            size, offset = zsize, zoffset
            directory_end_offset = record_offset
    if (
        disk != 0
        or directory_disk != 0
        or disk_count != count
        or count == 65535
        or size == 0xFFFFFFFF
        or offset == 0xFFFFFFFF
        or count > limits.max_archive_entries
        or size > _MAX_METADATA_BYTES
        or marker + 22 + comment_size != len(tail)
        or offset + size != directory_end_offset
    ):
        raise _invalid()
    source.seek(offset)
    directory_end = offset + size
    for _ in range(count):
        if source.tell() + 46 > directory_end:
            raise _invalid()
        fixed = _read_exact(source, 46)
        if fixed[:4] != b"PK\x01\x02":
            raise _invalid()
        version, flags, compression = struct.unpack_from("<HHH", fixed, 6)
        compressed, expanded = struct.unpack_from("<LL", fixed, 20)
        name_size, extra_size, entry_comment_size, start_disk = struct.unpack_from(
            "<4H", fixed, 28
        )
        local_offset = struct.unpack_from("<L", fixed, 42)[0]
        if (
            version > (45 if allow_zip64_sizes else 44)
            or flags & ~_ALLOWED_FLAGS
            or compression not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
            or start_disk != 0
            or not 0 < name_size <= _MAX_NAME_BYTES
            or source.tell() + name_size + extra_size + entry_comment_size
            > directory_end
        ):
            raise _invalid()
        source.seek(name_size, 1)
        compressed, expanded, local_offset = _zip_values(
            _read_exact(source, extra_size),
            compressed,
            expanded,
            local_offset,
            allow_zip64_sizes=allow_zip64_sizes,
        )
        if local_offset is None or local_offset + 30 > offset:
            raise _invalid()
        if compressed > limits.max_upload_bytes or expanded > limits.max_file_bytes:
            raise _invalid()
        source.seek(entry_comment_size, 1)
    if source.tell() != directory_end:
        raise _invalid()
    return offset


def _portable_parts(name: str) -> tuple[str, ...]:
    if not name or "\\" in name or name.startswith("/"):
        raise _invalid()
    path = name[:-1] if name.endswith("/") else name
    if len(path.encode("utf-8")) > 1024:
        raise _invalid()
    parts = tuple(path.split("/"))
    if len(parts) > 32:
        raise _invalid()
    for part in parts:
        normalized = unicodedata.normalize("NFC", part).casefold()
        if (
            not part
            or len(part.encode("utf-8")) > 240
            or part in (".", "..")
            or part.endswith((".", " "))
            or any(
                ord(char) < 32 or ord(char) == 127 or char in '<>:"|?*' for char in part
            )
            or normalized.split(".", 1)[0].rstrip(" .") in _RESERVED_NAMES
        ):
            raise _invalid()
    return parts


def _register_path(
    parts: tuple[str, ...],
    is_directory: bool,
    seen: dict[str, tuple[str, bool, bool]],
) -> None:
    for index in range(1, len(parts) + 1):
        spelling = "/".join(parts[:index])
        key = unicodedata.normalize("NFC", spelling).casefold()
        explicit = index == len(parts)
        directory = not explicit or is_directory
        existing = seen.get(key)
        if existing is not None:
            previous_spelling, previous_directory, previous_explicit = existing
            if (
                previous_spelling != spelling
                or not previous_directory
                or not directory
                or (explicit and previous_explicit)
            ):
                raise _invalid()
            explicit = explicit or previous_explicit
        seen[key] = (spelling, directory, explicit)


def _members_preflight(
    source: BinaryIO,
    archive: zipfile.ZipFile,
    directory_offset: int,
    limits: ImportLimits,
    *,
    allow_zip64_sizes: bool = False,
) -> tuple[_Member, ...]:
    seen: dict[str, tuple[str, bool, bool]] = {}
    members = []
    file_count = 0
    expanded_total = 0
    for info in archive.infolist():
        parts = _portable_parts(info.orig_filename)
        directory = info.is_dir()
        mode = info.external_attr >> 16
        file_type = stat.S_IFMT(mode)
        if (
            file_type not in (0, stat.S_IFDIR if directory else stat.S_IFREG)
            or (info.external_attr & 0x10 and not directory)
            or (directory and info.file_size != 0)
        ):
            raise _invalid()
        _register_path(parts, directory, seen)
        if not directory:
            file_count += 1
        expanded_total += info.file_size
        if (
            file_count > limits.max_files
            or info.file_size > limits.max_file_bytes
            or expanded_total > limits.max_total_bytes
            or info.file_size > info.compress_size * limits.max_compression_ratio
            or (
                info.compress_type == zipfile.ZIP_STORED
                and info.file_size != info.compress_size
            )
        ):
            raise _invalid()
        # ZipFile verifies the local filename and overlapping compressed regions.
        with archive.open(info):
            data_offset = source.tell()
        source.seek(info.header_offset)
        local = _read_exact(source, 30)
        version, flags, compression = struct.unpack_from("<HHH", local, 4)
        checksum, compressed, expanded = struct.unpack_from("<LLL", local, 14)
        name_size, extra_size = struct.unpack_from("<HH", local, 26)
        if (
            version > (45 if allow_zip64_sizes else 44)
            or flags != info.flag_bits
            or compression != info.compress_type
            or name_size > _MAX_NAME_BYTES
            or info.header_offset + 30 + name_size + extra_size != data_offset
            or data_offset + info.compress_size > directory_offset
        ):
            raise _invalid()
        source.seek(name_size, 1)
        compressed, expanded = _zip_sizes(
            _read_exact(source, extra_size),
            compressed,
            expanded,
            allow_zip64_sizes=allow_zip64_sizes,
        )
        if not flags & 8 and (checksum, compressed, expanded) != (
            info.CRC,
            info.compress_size,
            info.file_size,
        ):
            raise _invalid()
        if compressed > limits.max_upload_bytes or expanded > limits.max_file_bytes:
            raise _invalid()
        members.append(_Member(info, "/".join(parts), data_offset))
    return tuple(members)


def _stream_member(
    source: BinaryIO,
    member: _Member,
    output: BinaryIO | None,
    limits: ImportLimits,
    total_so_far: int,
) -> int:
    """Decode bounded chunks without trusting ZipExtFile's declared-length clamp."""
    info = member.info
    source.seek(member.data_offset)
    compressed_left = info.compress_size
    expanded = 0
    checksum = 0
    decoder = (
        zlib.decompressobj(-zlib.MAX_WBITS)
        if info.compress_type == zipfile.ZIP_DEFLATED
        else None
    )

    def consume(data: bytes) -> None:
        nonlocal expanded, checksum
        expanded += len(data)
        if (
            expanded > info.file_size
            or expanded > limits.max_file_bytes
            or total_so_far + expanded > limits.max_total_bytes
        ):
            raise _invalid()
        checksum = zlib.crc32(data, checksum)
        if output is not None:
            output.write(data)

    while compressed_left:
        chunk = _read_exact(source, min(_CHUNK_BYTES, compressed_left))
        compressed_left -= len(chunk)
        if decoder is None:
            consume(chunk)
            continue
        pending = chunk
        while True:
            decoded = decoder.decompress(pending, _CHUNK_BYTES)
            consume(decoded)
            if decoder.unused_data:
                raise _invalid()
            pending = decoder.unconsumed_tail
            # zlib may retain output even after consuming the final input byte.
            if not pending and len(decoded) < _CHUNK_BYTES:
                break
        if decoder.eof and compressed_left:
            raise _invalid()
    if decoder is not None and not decoder.eof:
        raise _invalid()
    if expanded != info.file_size or checksum != info.CRC:
        raise _invalid()
    return expanded


def extract_zip(
    source: Path,
    destination: Path,
    *,
    limits: ImportLimits,
    allow_zip64_sizes: bool = False,
    storage_root: Path | None = None,
) -> ArchiveResult:
    """Extract one archive into a new directory; remove that directory on failure."""
    destination = Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        raise ImportValidationError("Das ZIP-Ziel muss ein neues Verzeichnis sein.")
    created_root: Path | None = None
    try:
        with Path(source).open("rb") as handle:
            directory_offset = _central_directory_preflight(
                handle, limits, allow_zip64_sizes=allow_zip64_sizes
            )
            with zipfile.ZipFile(handle) as archive:
                members = _members_preflight(
                    handle,
                    archive,
                    directory_offset,
                    limits,
                    allow_zip64_sizes=allow_zip64_sizes,
                )
                required = sum(member.info.file_size for member in members)
                if storage_root is not None:
                    StorageBudget(storage_root).ensure(
                        required, purpose="das Entpacken"
                    )
                if (
                    shutil.disk_usage(destination.parent).free
                    < required + 256 * 1024**2
                ):
                    raise ImportValidationError(
                        "Zu wenig freier Speicher zum Entpacken des Datensatzes."
                    )
                destination.mkdir()
                created_root = destination.resolve(strict=True)
                entries = []
                expanded_total = 0
                for member in members:
                    target = destination.joinpath(*member.relative_path.split("/"))
                    if member.info.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                        _stream_member(handle, member, None, limits, expanded_total)
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with target.open("xb") as output:
                        size = _stream_member(
                            handle, member, output, limits, expanded_total
                        )
                    expanded_total += size
                    entries.append(ArchiveEntry(member.relative_path, target, size))
                return ArchiveResult(tuple(entries), len(members), expanded_total)
    except (
        OSError,
        EOFError,
        ValueError,
        RuntimeError,
        NotImplementedError,
        zipfile.BadZipFile,
        zlib.error,
    ) as exc:
        if created_root is not None:
            # Only recursively remove the exact newly created staging directory.
            if not destination.is_symlink() and destination.resolve() == created_root:
                shutil.rmtree(destination)
        if isinstance(exc, ImportValidationError):
            raise
        raise _invalid() from None
