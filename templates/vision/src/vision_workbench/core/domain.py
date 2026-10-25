"""Pure domain rules for confirmed labels and defect detection.

A defect score measures observed defect confidence; it is never a probability
that an image is good. Coordinates are normalized to the original image.
"""

from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from numbers import Number
from typing import Iterable

DEFECT_CLASS_ID = 0
DEFECT_CLASS_NAME = "defect"
DEFECT_DISPLAY_NAME = "Fehlerbereich"


class ImageLabel(StrEnum):
    """Dataset annotation state displayed in import, labeling and quality results."""

    UNLABELED = "unlabeled"
    GOOD = "good"
    BAD = "bad"

    @property
    def display_name(self) -> str:
        """Render the dataset/quality label in the German workbench UI."""
        return {
            self.UNLABELED: "Unbearbeitet",
            self.GOOD: "Fehlerfrei",
            self.BAD: "Ausschuss",
        }[self]


class ModelStatus(StrEnum):
    """Human-reviewed model lifecycle, independent of successful training."""

    DRAFT = "draft"
    TESTED = "tested"
    RELEASED = "released"
    ARCHIVED = "archived"

    @property
    def display_name(self) -> str:
        """Render the model lifecycle state in selectors and release controls."""
        return {
            self.DRAFT: "Entwurf",
            self.TESTED: "Getestet",
            self.RELEASED: "Freigegeben",
            self.ARCHIVED: "Archiviert",
        }[self]


def _unit_number(value: object, name: str) -> float:
    if isinstance(value, (bool, complex)) or not isinstance(value, Number):
        raise ValueError(f"{name} must be a real number between 0 and 1")
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} must be a finite real number") from exc
    if not isfinite(result) or not 0 <= result <= 1:
        raise ValueError(f"{name} must be finite and between 0 and 1")
    return result


@dataclass(frozen=True)
class Box:
    """Validated normalized raw-pixel coordinates shared by annotations and inference."""

    x_min: float
    y_min: float
    x_max: float
    y_max: float

    def __post_init__(self) -> None:
        for name in ("x_min", "y_min", "x_max", "y_max"):
            object.__setattr__(self, name, _unit_number(getattr(self, name), name))
        if self.x_min >= self.x_max or self.y_min >= self.y_max:
            raise ValueError("A defect box must have positive width and height")

    def to_yolo(self) -> tuple[float, float, float, float]:
        """Return normalized center_x, center_y, width and height."""
        return (
            (self.x_min + self.x_max) / 2,
            (self.y_min + self.y_max) / 2,
            self.x_max - self.x_min,
            self.y_max - self.y_min,
        )


@dataclass(frozen=True)
class Annotation:
    """Editable label/boxes; only complete confirmed annotations may enter snapshots."""

    label: ImageLabel
    boxes: tuple[Box, ...] = ()
    confirmed: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "label", ImageLabel(self.label))
        try:
            boxes = tuple(self.boxes)
        except TypeError as exc:
            raise ValueError("boxes must be a sequence of Box values") from exc
        if not all(isinstance(box, Box) for box in boxes):
            raise ValueError("boxes must contain only Box values")
        object.__setattr__(self, "boxes", boxes)
        if not isinstance(self.confirmed, bool):
            raise ValueError("confirmed must be a boolean")
        if self.label is ImageLabel.GOOD and self.boxes:
            raise ValueError("Good images cannot contain defect boxes")
        if self.confirmed:
            validate_for_training(self)


def validate_for_training(annotation: Annotation) -> None:
    """Reject incomplete annotations while allowing them as autosave drafts."""
    if not isinstance(annotation, Annotation):
        raise ValueError("An Annotation is required")
    if annotation.label is ImageLabel.UNLABELED:
        raise ValueError("An image must be labeled before training")
    if not annotation.confirmed:
        raise ValueError("An annotation must be confirmed before training")
    if annotation.label is ImageLabel.GOOD and annotation.boxes:
        raise ValueError("Good images cannot contain defect boxes")
    if annotation.label is ImageLabel.BAD and not annotation.boxes:
        raise ValueError("Bad images require at least one defect box")


@dataclass(frozen=True)
class Detection:
    """One validated defect box and observed detector score."""

    box: Box
    score: float

    def __post_init__(self) -> None:
        if not isinstance(self.box, Box):
            raise ValueError("A detection requires a Box")
        object.__setattr__(self, "score", _unit_number(self.score, "score"))


@dataclass(frozen=True)
class Prediction:
    """Thresholded quality decision; retain the highest score even for good images."""

    label: ImageLabel
    defect_score: float
    detections: tuple[Detection, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "label", ImageLabel(self.label))
        object.__setattr__(
            self, "defect_score", _unit_number(self.defect_score, "defect_score")
        )
        try:
            detections = tuple(self.detections)
        except TypeError as exc:
            raise ValueError(
                "detections must be a sequence of Detection values"
            ) from exc
        if not all(isinstance(detection, Detection) for detection in detections):
            raise ValueError("detections must contain only Detection values")
        object.__setattr__(self, "detections", detections)
        if self.label is ImageLabel.UNLABELED:
            raise ValueError("A prediction must be good or bad")
        if (self.label is ImageLabel.BAD) != bool(self.detections):
            raise ValueError(
                "A bad prediction requires detections; a good one has none"
            )
        if any(detection.score > self.defect_score for detection in self.detections):
            raise ValueError("defect_score cannot be below an observed detection score")


def decide_quality(detections: Iterable[Detection], threshold: float) -> Prediction:
    """Classify as bad iff any defect score is strictly above the threshold.

    Keep the maximum score from *all* observed detections even if none pass the
    threshold, so a good result is not mistaken for high good confidence.
    """
    threshold = _unit_number(threshold, "threshold")
    observed = tuple(detections)
    if not all(isinstance(detection, Detection) for detection in observed):
        raise ValueError("detections must contain only Detection values")
    selected = tuple(detection for detection in observed if detection.score > threshold)
    return Prediction(
        label=ImageLabel.BAD if selected else ImageLabel.GOOD,
        defect_score=max((detection.score for detection in observed), default=0.0),
        detections=selected,
    )
