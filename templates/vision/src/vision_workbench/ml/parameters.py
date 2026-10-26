"""Validated model parameters shared by training and inference."""

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class TrainingParameters:
    """Validated per-run YOLO settings persisted before the queue accepts work."""

    size: str = "nano"
    epochs: int = 30
    image_size: int = 640
    batch_size: int = 4  # -1 means GPU auto / CPU fallback 4
    learning_rate: float = 0.001
    patience: int = 10
    seed: int = 42
    evaluation_threshold: float = 0.25

    def __post_init__(self) -> None:
        if self.size not in {"nano", "small", "medium", "large"}:
            raise ValueError("Unbekannte Modellgröße.")
        for name, low, high in (
            ("epochs", 1, 1000),
            ("image_size", 64, 1536),
            ("patience", 0, 1000),
            ("seed", 0, 2**32 - 1),
        ):
            value = getattr(self, name)
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"Ungültiger Trainingsparameter: {name}.")
        if self.image_size % 32:
            raise ValueError("Die Bildgröße muss durch 32 teilbar sein.")
        if type(self.batch_size) is not int or self.batch_size not in {
            -1,
            *range(1, 65),
        }:
            raise ValueError("Batchgröße muss Auto oder 1 bis 64 sein.")
        for name, low, high in (
            ("learning_rate", 1e-6, 0.1),
            ("evaluation_threshold", 0.0, 1.0),
        ):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not isfinite(value)
                or not low <= value <= high
            ):
                raise ValueError(f"Ungültiger Trainingsparameter: {name}.")

    @property
    def base_model(self) -> str:
        """Map the UI size to one of the pinned official YOLO26 base weights."""
        return (
            "yolo26"
            + {"nano": "n", "small": "s", "medium": "m", "large": "l"}[self.size]
            + ".pt"
        )
