"""Bounded checks for readable JPEG/PNG and metadata-free import previews."""

import re
import unicodedata
import warnings
import zlib
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageFile

from vision_workbench.core.errors import ImportValidationError
from vision_workbench.datasets.limits import ImportLimits


@dataclass(frozen=True)
class ValidatedImage:
    """Readable image checked against resource limits, with decoder caveats."""

    normalized_name: str
    sha256: str
    media_type: str
    width: int
    height: int
    size_bytes: int
    thumbnail: bytes
    warnings: tuple[str, ...] = ()
    orientation: int = 1


_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    f"{prefix}{digit}" for prefix in ("COM", "LPT") for digit in "123456789¹²³"
}
_MAX_NAME_BYTES = 180
_JPEG_DECODING_WARNING = (
    "Das JPEG ist lesbar; beschädigte Bildbereiche können bei der automatischen Prüfung unentdeckt bleiben. "
    "Bitte die Vorschau prüfen."
)


def _truncate_utf8(value: str, limit: int) -> str:
    return value.encode("utf-8")[:limit].decode("utf-8", errors="ignore")


def normalize_filename(name: str) -> str:
    """Return a portable display basename, never an upload-supplied target path."""
    name = unicodedata.normalize("NFC", re.split(r"[/\\]", name)[-1])
    name = "".join(
        "_"
        if unicodedata.category(character).startswith("C") or character in '<>:"|?*'
        else character
        for character in name
    ).strip(" .")
    if not name:
        name = "bild"
    if name.split(".", 1)[0].rstrip(" .").upper() in _RESERVED_NAMES:
        name = "_" + name
    if len(name.encode("utf-8")) > _MAX_NAME_BYTES:
        suffix = Path(name).suffix
        if len(suffix.encode("utf-8")) > 12:
            suffix = ""
        stem = name[: -len(suffix)] if suffix else name
        name = (
            _truncate_utf8(stem, _MAX_NAME_BYTES - len(suffix.encode("utf-8"))).rstrip(
                " ."
            )
            + suffix
        )
    return name


def _check_png_container(raw: bytes) -> None:
    """Pillow.verify omits the final IEND CRC; require every complete chunk."""
    position = 8
    data = memoryview(raw)
    while position + 12 <= len(raw):
        length = int.from_bytes(data[position : position + 4], "big")
        end = position + 12 + length
        if end > len(raw):
            break
        kind = raw[position + 4 : position + 8]
        checksum = zlib.crc32(data[position + 4 : position + 8 + length])
        expected = int.from_bytes(data[position + 8 + length : end], "big")
        if checksum != expected:
            break
        if kind == b"IEND":
            if length == 0 and end == len(raw):
                return
            break
        position = end
    raise ImportValidationError("Die PNG-Datei ist beschädigt oder unvollständig.")


def _check_image(image: Image.Image, limits: ImportLimits) -> None:
    if image.format not in ("JPEG", "PNG"):
        raise ImportValidationError(
            "Es werden ausschließlich JPEG- und PNG-Bilder unterstützt."
        )
    width, height = image.size
    if (
        width <= 0
        or height <= 0
        or width > limits.max_dimension
        or height > limits.max_dimension
    ):
        raise ImportValidationError(
            "Die Bildabmessungen überschreiten die erlaubte Grenze."
        )
    if width * height > limits.max_pixels:
        raise ImportValidationError("Das Bild überschreitet die erlaubte Pixelzahl.")
    if getattr(image, "n_frames", 1) != 1 or getattr(image, "is_animated", False):
        raise ImportValidationError(
            "Animierte Bilder und Bilder mit mehreren Frames sind nicht erlaubt."
        )


def validate_image(
    path: Path, original_name: str, *, limits: ImportLimits
) -> ValidatedImage:
    """Check readable pixels and resource limits, and hash unchanged source bytes.

    Callers must retain the checked staging file unchanged until publication.
    The preview has the same pixel orientation as the stored source image.
    JPEG decode success does not establish integrity: Pillow suppresses native
    recoverable JPEG warnings. Every JPEG therefore carries a preview warning.
    """
    try:
        with path.open("rb") as source:
            raw = source.read(limits.max_file_bytes + 1)
        if len(raw) > limits.max_file_bytes:
            raise ImportValidationError(
                "Die Bilddatei überschreitet die erlaubte Dateigröße."
            )
        if not raw:
            raise ImportValidationError("Die Bilddatei ist leer.")
        # Fail closed if another component has globally enabled tolerant decoding.
        # Never change Pillow process-wide settings during a concurrent import.
        if ImageFile.LOAD_TRUNCATED_IMAGES:
            raise ImportValidationError(
                "Die Bildprüfung ist mit der aktuellen Decoderkonfiguration nicht verfügbar."
            )
        notices: list[str] = []
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw), formats=("JPEG", "PNG")) as probe:
                _check_image(probe, limits)
                image_format = probe.format
                if image_format == "PNG":
                    _check_png_container(raw)
                elif not raw.endswith(b"\xff\xd9"):
                    raise ImportValidationError(
                        "Die JPEG-Datei ist beschädigt oder unvollständig."
                    )
                probe.verify()
                if image_format == "JPEG":
                    # Pillow 12.3 suppresses native warnings, including early EOI:
                    # https://github.com/python-pillow/Pillow/blob/12.3.0/src/libImaging/JpegDecode.c
                    notices.append(_JPEG_DECODING_WARNING)
            with Image.open(BytesIO(raw), formats=("JPEG", "PNG")) as decoded:
                _check_image(decoded, limits)
                decoded.load()
                width, height = decoded.size
                orientation = decoded.getexif().get(274, 1)
                if type(orientation) is not int or orientation not in range(1, 9):
                    raise ImportValidationError("Ungültige EXIF-Ausrichtung.")
                if orientation != 1:
                    notices.append(
                        "Die EXIF-Ausrichtung wurde nicht angewendet; Koordinaten beziehen sich auf die gespeicherten Pixel."
                    )
                mode = (
                    "RGBA"
                    if decoded.mode in ("RGBA", "LA") or "transparency" in decoded.info
                    else "RGB"
                )
                converted = decoded.convert(mode)
                try:
                    converted.thumbnail(
                        (limits.thumbnail_edge, limits.thumbnail_edge),
                        Image.Resampling.LANCZOS,
                    )
                    # A fresh image carries no EXIF, ICC, comments, or PNG text.
                    with Image.new(mode, converted.size) as preview:
                        preview.paste(converted)
                        with BytesIO() as output:
                            preview.save(output, format="PNG")
                            thumbnail = output.getvalue()
                finally:
                    converted.close()
        name = normalize_filename(original_name)
        suffix = Path(name).suffix
        expected = ".jpg" if image_format == "JPEG" else ".png"
        accepted = (".jpg", ".jpeg") if image_format == "JPEG" else (".png",)
        if suffix.lower() not in accepted:
            notices.append(
                "Die Dateiendung wurde anhand des tatsächlichen Bildformats korrigiert."
            )
        stem = name[: -len(suffix)] if suffix else name
        name = normalize_filename(stem + expected)
        return ValidatedImage(
            normalized_name=name,
            sha256=sha256(raw).hexdigest(),
            media_type="image/jpeg" if image_format == "JPEG" else "image/png",
            width=width,
            height=height,
            size_bytes=len(raw),
            thumbnail=thumbnail,
            warnings=tuple(notices),
            orientation=orientation,
        )
    except ImportValidationError:
        raise
    except Exception:
        raise ImportValidationError(
            "Die Datei konnte nicht als lesbares JPEG- oder PNG-Bild verarbeitet werden."
        ) from None
