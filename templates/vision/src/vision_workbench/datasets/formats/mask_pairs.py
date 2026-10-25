"""Generic train/test PNG pairs from an already bounded ZIP extraction.

The official format pairs <id>.png with <id>_GT.png in the same split directory.
One enclosing box covers all foreground pixels, including disconnected regions.
Masks are annotation inputs only and never become dataset images.
"""

from dataclasses import dataclass
from pathlib import PurePosixPath

from PIL import Image, ImageChops

from vision_workbench.core.domain import Annotation, Box, ImageLabel
from vision_workbench.core.errors import ImportValidationError
from vision_workbench.datasets.archive import ArchiveEntry
from vision_workbench.datasets.image_validation import validate_image
from vision_workbench.datasets.limits import ImportLimits


@dataclass(frozen=True)
class MaskPairImage:
    """One train/test image with an unconfirmed label derived from its paired mask."""

    relative_path: str
    annotation: Annotation
    source_split: str
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class MaskPairIssue:
    """Visible rejection for an incomplete or incompatible Bild-/Maskenpaare pair."""

    source_name: str
    message: str


@dataclass(frozen=True)
class MaskPairDataset:
    """Preview proposals and annotation budgets from the inspected mask archive."""

    images: tuple[MaskPairImage, ...]
    issues: tuple[MaskPairIssue, ...]
    label_bytes: int
    box_count: int


def _mask_root(name: str) -> str | None:
    path = PurePosixPath(name)
    if path.name.endswith("_GT.png") and path.parent.name in {"train", "test"}:
        return str(path.parent.parent)
    return None


def _annotation(
    image: ArchiveEntry,
    mask: ArchiveEntry,
    limits: ImportLimits,
    *,
    allow_jpeg: bool = False,
) -> Annotation:
    """Validate a binary mask and derive one box enclosing all foreground pixels."""
    checked = validate_image(mask.path, mask.relative_path, limits=limits)
    if checked.media_type != "image/png" or checked.orientation != 1:
        raise ImportValidationError(
            "Bild-/Maskenpaare-Masken müssen PNG ohne EXIF-Drehung sein."
        )
    try:
        with Image.open(image.path) as original:
            if original.format not in ({"PNG", "JPEG"} if allow_jpeg else {"PNG"}):
                raise ImportValidationError(
                    "Bild-/Maskenpaare-Bilder müssen PNG-Dateien sein."
                )
            if original.size != (checked.width, checked.height):
                raise ImportValidationError(
                    "Bild-/Maskenpaare-Bild und Maske haben unterschiedliche Abmessungen."
                )
        with Image.open(mask.path) as source:
            if source.mode not in {"1", "L", "P", "RGB", "RGBA"}:
                raise ImportValidationError(
                    "Bild-/Maskenpaare-Masken benötigen binäre 1- oder 8-Bit-Pixel."
                )
            # Validate exact displayed grayscale values; do not silently threshold
            # arbitrary colored/probabilistic masks or drop transparent defects.
            rgba = source.convert("RGBA")
            red, green, blue, alpha = rgba.split()
            if alpha.getextrema() != (255, 255):
                raise ImportValidationError(
                    "Bild-/Maskenpaare-Masken dürfen keine transparenten Pixel enthalten."
                )
            if (
                ImageChops.difference(red, green).getbbox()
                or ImageChops.difference(red, blue).getbbox()
            ):
                raise ImportValidationError(
                    "Bild-/Maskenpaare-Masken müssen binäre Graustufen enthalten."
                )
            values = {value for value, count in enumerate(red.histogram()) if count}
            if not (values <= {0, 1} or values <= {0, 255}):
                raise ImportValidationError(
                    "Bild-/Maskenpaare-Masken benötigen die Werte 0/1 oder 0/255."
                )
            bounds = red.getbbox()
    except (OSError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ImportValidationError(
            "Bild-/Maskenpaare-Bild oder Maske ist nicht lesbar."
        ) from None
    if bounds is None:
        return Annotation(ImageLabel.GOOD)
    left, top, right, bottom = bounds
    return Annotation(
        ImageLabel.BAD,
        boxes=(
            Box(
                left / checked.width,
                top / checked.height,
                right / checked.width,
                bottom / checked.height,
            ),
        ),
    )


def inspect_mask_pairs(
    entries: tuple[ArchiveEntry, ...],
    *,
    limits: ImportLimits,
    other_dataset: bool = False,
) -> MaskPairDataset | None:
    """Inspect bounded archive pairs; masks generate proposals but never dataset images."""
    roots = {_mask_root(entry.relative_path) for entry in entries} - {None}
    if not roots:
        return None
    if len(roots) != 1 or other_dataset:
        raise ImportValidationError(
            "Mehrere oder gemischte Datensatzformate in einem ZIP sind nicht eindeutig."
        )
    root = PurePosixPath(next(iter(roots)))
    indexed = {entry.relative_path: entry for entry in entries}
    masks = [entry for entry in entries if _mask_root(entry.relative_path) is not None]
    label_bytes = sum(entry.size_bytes for entry in masks)
    if label_bytes > limits.max_annotation_bytes:
        raise ImportValidationError(
            "Die Bild-/Maskenpaare-Masken überschreiten das Annotationsbudget."
        )
    images, issues, consumed = [], [], set()
    box_count = 0
    for name in sorted(indexed):
        path = PurePosixPath(name)
        if path.parent.parent != root or path.parent.name not in {"train", "test"}:
            continue
        if path.suffix != ".png" or path.name.endswith("_GT.png"):
            continue
        consumed.add(name)
        mask_name = str(path.with_name(path.stem + "_GT.png"))
        if mask_name not in indexed:
            issues.append(
                MaskPairIssue(
                    name,
                    "Die Bild-/Maskenpaare-Maske fehlt; das Bild erhält kein automatisches Label.",
                )
            )
            continue
        consumed.add(mask_name)
        try:
            annotation = _annotation(indexed[name], indexed[mask_name], limits)
        except ImportValidationError as exc:
            issues.append(MaskPairIssue(name, str(exc)))
            continue
        box_count += len(annotation.boxes)
        if box_count > limits.max_annotation_boxes:
            raise ImportValidationError(
                "Die Bild-/Maskenpaare-Boxen überschreiten das Annotationsbudget."
            )
        warning = (
            "Bild-/Maskenpaare: Eine umschließende Box umfasst alle Defektpixel, auch getrennte Bereiche. Bitte prüfen."
            if annotation.boxes
            else "Bild-/Maskenpaare: Die leere Maske schlägt Fehlerfrei vor. Bitte prüfen."
        )
        images.append(MaskPairImage(name, annotation, path.parent.name, (warning,)))
    for name in sorted(indexed.keys() - consumed):
        reason = (
            "Bild-/Maskenpaare-Maske ohne zugehöriges PNG-Bild; nicht als Bild importiert."
            if _mask_root(name) is not None
            else "Diese Datei gehört nicht zu den erkannten Bild-/Maskenpaare-Bild-/Maskenpaaren."
        )
        issues.append(MaskPairIssue(name, reason))
    return MaskPairDataset(tuple(images), tuple(issues), label_bytes, box_count)
