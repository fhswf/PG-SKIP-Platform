"""Developer-approved camera photos through the existing atomic YOLO importer."""

import re
from base64 import b64decode
from dataclasses import dataclass
from io import BytesIO
from zipfile import ZIP_STORED, ZipFile

from PIL import Image, ImageFile

from vision_workbench.core.access import Principal, require_developer
from vision_workbench.core.domain import (
    Annotation,
    Box,
    validate_for_training,
)
from vision_workbench.datasets.import_service import ImportResult, ImportService, Upload
from vision_workbench.storage.repository import Repository

MAX_PHOTO_BYTES = 2 * 1024**2
MAX_PHOTO_EDGE = 2048
MAX_PHOTO_BOXES = 1000


@dataclass(frozen=True)
class CameraPhoto:
    """One transient, unannotated JPEG owned by the authenticated developer."""

    id: str
    owner: str
    raw: bytes
    width: int
    height: int


def parse_photo(event: object, *, actor: Principal) -> CameraPhoto:
    """Authorize before decoding and bound both encoded and decoded photo sizes."""
    require_developer(actor)
    if (
        not isinstance(event, dict)
        or set(event) != {"stream", "sequence", "jpeg"}
        or not isinstance(event["stream"], str)
        or re.fullmatch(r"[a-zA-Z0-9-]{1,64}", event["stream"]) is None
        or type(event["sequence"]) is not int
        or not 1 <= event["sequence"] < 2**53
        or not isinstance(event["jpeg"], str)
        or len(event["jpeg"]) > ((MAX_PHOTO_BYTES + 2) // 3) * 4
    ):
        raise ValueError("Ungültige Kameraaufnahme.")
    raw = b64decode(event["jpeg"], validate=True)
    width, height = _validate_jpeg(raw)
    return CameraPhoto(
        f"{event['stream']}-{event['sequence']}", actor.subject, raw, width, height
    )


def _validate_jpeg(raw: bytes) -> tuple[int, int]:
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_PHOTO_BYTES:
        raise ValueError("Die Aufnahme überschreitet 2 MiB oder ist leer.")
    if ImageFile.LOAD_TRUNCATED_IMAGES or not raw.endswith(b"\xff\xd9"):
        raise ValueError("Die Aufnahme ist unvollständig.")
    try:
        with Image.open(BytesIO(raw), formats=("JPEG",)) as image:
            if (
                not 0 < image.width <= MAX_PHOTO_EDGE
                or not 0 < image.height <= MAX_PHOTO_EDGE
            ):
                raise ValueError("Die Aufnahme überschreitet 2048 Pixel Kantenlänge.")
            if image.getexif().get(274, 1) != 1:
                raise ValueError(
                    "Die Aufnahme besitzt eine nicht unterstützte Bildrotation."
                )
            image.load()
            return image.size
    except (OSError, Image.DecompressionBombError):
        raise ValueError(
            "Die Kamera hat keine gültige JPEG-Aufnahme geliefert."
        ) from None


def save_photo(
    repository: Repository,
    project_id: str,
    photo: CameraPhoto,
    annotation: Annotation,
    *,
    actor: Principal,
) -> ImportResult:
    """Save only explicit confirmed labels; duplicates cannot overwrite existing labels."""
    require_developer(actor)
    if not isinstance(photo, CameraPhoto) or photo.owner != actor.subject:
        raise PermissionError("Diese Aufnahme gehört zu einer anderen Anmeldung.")
    if re.fullmatch(r"[a-zA-Z0-9-]{1,96}", photo.id) is None:
        raise ValueError("Ungültige Aufnahme-ID.")
    validate_for_training(annotation)
    if len(annotation.boxes) > MAX_PHOTO_BOXES:
        raise ValueError("Zu viele Fehlerbereiche.")
    if _validate_jpeg(photo.raw) != (photo.width, photo.height):
        raise ValueError("Die Aufnahmegröße wurde verändert.")
    label = "".join(
        "0 " + " ".join(format(value, ".17g") for value in box.to_yolo()) + "\n"
        for box in annotation.boxes
    )
    # Mark new camera examples as train: production near-duplicates must not
    # automatically enter a test set. Existing holdouts stay unchanged.
    with BytesIO() as stream:
        with ZipFile(stream, "w", compression=ZIP_STORED) as archive:
            archive.writestr("data.yaml", "train: train/images\nnames: [defect]\n")
            archive.writestr(f"train/images/camera-{photo.id}.jpg", photo.raw)
            archive.writestr(f"train/labels/camera-{photo.id}.txt", label)
        stream.seek(0)
        with ImportService(repository).prepare(
            project_id, [Upload("camera.zip", stream)], actor=actor
        ) as preview:
            if preview.summary.valid_images != 1 or preview.issues:
                raise ValueError(
                    "Die Kameraaufnahme konnte nicht vollständig geprüft werden."
                )
            return preview.commit(actor=actor, confirm_annotations=True)


def parse_boxes(event: object, photo: CameraPhoto, revision: int) -> tuple[Box, ...]:
    """Reject stale editor messages and unbounded/invalid normalized geometries."""
    if (
        not isinstance(event, dict)
        or set(event) != {"image_id", "revision", "boxes"}
        or event["image_id"] != photo.id
        or type(event["revision"]) is not int
        or event["revision"] != revision
        or not isinstance(event["boxes"], list)
        or len(event["boxes"]) > MAX_PHOTO_BOXES
    ):
        raise ValueError("Ungültige oder veraltete Fehlerboxen.")
    try:
        return tuple(Box(**box) for box in event["boxes"])
    except (TypeError, ValueError):
        raise ValueError("Ungültige Boxkoordinaten.") from None
