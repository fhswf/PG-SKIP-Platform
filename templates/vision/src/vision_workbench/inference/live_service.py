"""Validate transient browser frames and apply Vision's existing quality rule.

The camera adapter sends bounded JPEGs, never Upload objects. This path has no
staging directory, database write, export archive or frame logging.
"""

from dataclasses import dataclass
from io import BytesIO
from time import monotonic

from PIL import Image, ImageFile

from vision_workbench.core.access import Principal
from vision_workbench.core.domain import Prediction, decide_quality
from vision_workbench.inference.model_loader import ModelRuntime
from vision_workbench.training.service import TrainingService

MAX_FRAME_BYTES = 512 * 1024
MAX_FRAME_EDGE = 640
MAX_FPS = 4


@dataclass(frozen=True)
class LiveResult:
    """One frame's decision and latency; pixels remain owned by the caller."""

    prediction: Prediction
    latency_ms: float
    hardware: dict


def infer_frame(
    runtime: ModelRuntime,
    model_id: str,
    raw: bytes,
    threshold: float,
    *,
    actor: Principal,
) -> LiveResult:
    """Decode one bounded JPEG in memory and reuse the authorized model runtime.

    Bounds precede pixel decoding. Invalid/truncated frames produce no quality
    decision. Coordinates use the exact, unmirrored browser canvas pixels.
    """
    try:
        TrainingService(runtime.repository).authorize_threshold(
            model_id, threshold, actor=actor
        )
    except PermissionError:
        runtime.clear()
        raise
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_FRAME_BYTES:
        raise ValueError("Das Kameraframe ist leer oder überschreitet 512 KiB.")
    if ImageFile.LOAD_TRUNCATED_IMAGES or not raw.endswith(b"\xff\xd9"):
        raise ValueError("Das Kameraframe ist unvollständig.")
    started = monotonic()
    try:
        with Image.open(BytesIO(raw), formats=("JPEG",)) as source:
            if (
                not 0 < source.width <= MAX_FRAME_EDGE
                or not 0 < source.height <= MAX_FRAME_EDGE
            ):
                raise ValueError("Das Kameraframe überschreitet 640 Pixel Kantenlänge.")
            source.load()
            with source.convert("RGB") as image:
                detections, hardware = runtime.infer_image(model_id, image, actor=actor)
    except PermissionError:
        raise
    except (OSError, Image.DecompressionBombError):
        raise ValueError("Die Kamera hat kein lesbares JPEG-Frame geliefert.") from None
    return LiveResult(
        decide_quality(detections, threshold), (monotonic() - started) * 1000, hardware
    )
