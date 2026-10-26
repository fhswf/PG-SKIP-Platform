"""Deterministic, label-stratified splits preserving imported evaluation sets."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from math import floor, isfinite
from typing import Iterable

from vision_workbench.core.domain import ImageLabel, validate_for_training
from vision_workbench.storage.repository import ImageRecord, annotations_equivalent


@dataclass(frozen=True)
class SplitSettings:
    """Validated seed and holdout fractions for reproducible snapshot construction."""

    seed: int = 42
    validation_fraction: float = 0.2
    test_fraction: float = 0.2

    def __post_init__(self) -> None:
        if type(self.seed) is not int or not 0 <= self.seed <= 2**32 - 1:
            raise ValueError("Der Split-Seed muss zwischen 0 und 4294967295 liegen.")
        for value in (self.validation_fraction, self.test_fraction):
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not isfinite(value)
                or not 0 <= value < 1
            ):
                raise ValueError("Split-Anteile müssen zwischen 0 und 1 liegen.")
        if (
            self.validation_fraction <= 0
            or self.validation_fraction + self.test_fraction >= 1
        ):
            raise ValueError(
                "Validation benötigt einen positiven Anteil; für Training muss ein Rest bleiben."
            )


@dataclass(frozen=True)
class SplitItem:
    """One deduplicated image assigned to a snapshot's train/validation/test split."""

    image: ImageRecord
    split: str


@dataclass(frozen=True)
class SplitPlan:
    """Deterministic assignments plus quality caveats shown before snapshot publication."""

    items: tuple[SplitItem, ...]
    warnings: tuple[str, ...]
    duplicate_count: int

    @property
    def counts(self) -> dict[str, dict[str, int]]:
        """Summarize class counts per split for snapshot preview and manifest."""
        counts = {
            split: {label.value: 0 for label in (ImageLabel.GOOD, ImageLabel.BAD)}
            for split in ("train", "val", "test")
        }
        for item in self.items:
            counts[item.split][item.image.annotation.label.value] += 1
        return counts


def plan_split(images: Iterable[ImageRecord], settings: SplitSettings) -> SplitPlan:
    """Validate confirmed labels, deduplicate hashes and preserve imported evaluation sets."""
    unique: dict[str, ImageRecord] = {}
    duplicates = 0
    for image in images:
        if image.source_split not in {None, "train", "val", "test"}:
            raise ValueError("Unbekannter Herkunfts-Split.")
        try:
            validate_for_training(image.annotation)
        except ValueError:
            raise ValueError(
                f"Bild {image.original_name}: Label und Defektboxen müssen vollständig und bestätigt sein."
            ) from None
        previous = unique.get(image.sha256)
        if previous:
            duplicates += 1
            if (
                previous.source_split != image.source_split
                or not annotations_equivalent(previous.annotation, image.annotation)
            ):
                raise ValueError(
                    "Eine SHA-Dublette besitzt widersprüchliche Labels oder Herkunfts-Splits."
                )
            continue
        unique[image.sha256] = image
    if not unique:
        raise ValueError("Der Datensatz enthält keine bestätigten Bilder.")
    if len({image.project_id for image in unique.values()}) != 1:
        raise ValueError(
            "Ein Trainingsdatensatz darf nur Bilder eines Projekts enthalten."
        )
    ordered = sorted(
        unique.values(),
        key=lambda image: (
            sha256(f"vision-split-v1:{settings.seed}:{image.sha256}".encode()).digest(),
            image.sha256,
        ),
    )
    has_test = any(image.source_split == "test" for image in ordered)
    has_val = any(image.source_split == "val" for image in ordered)
    assigned = {
        image.sha256: image.source_split
        for image in ordered
        if image.source_split in {"val", "test"}
    }
    for label in (ImageLabel.GOOD, ImageLabel.BAD):
        group = [image for image in ordered if image.annotation.label is label]
        free = [image for image in group if image.source_split is None]
        imported_train = [image for image in group if image.source_split == "train"]
        # Imported train images never enter test. Preserve all imported test/val
        # sets; generated hold-outs use only still-unassigned content hashes.
        test_count = 0
        if not has_test and settings.test_fraction:
            reserve = (
                max(0, 2 - len(imported_train))
                if not has_val
                else max(0, 1 - len(imported_train))
            )
            test_count = (
                min(
                    max(0, len(free) - reserve),
                    max(1, floor(len(free) * settings.test_fraction + 0.5)),
                )
                if free
                else 0
            )
        for image in free[:test_count]:
            assigned[image.sha256] = "test"
        remaining = {image.sha256 for image in free[test_count:]}
        pool = [
            image
            for image in group
            if image.source_split == "train" or image.sha256 in remaining
        ]
        validation_count = 0
        if not has_val and pool:
            # Relative to this class's candidate train population, excluding an
            # official test set. For generated test, maintain requested fractions.
            fraction = (
                settings.validation_fraction / (1 - settings.test_fraction)
                if not has_test
                else settings.validation_fraction
            )
            validation_count = min(
                max(0, len(pool) - 1), max(1, floor(len(pool) * fraction + 0.5))
            )
        for image in pool[:validation_count]:
            assigned[image.sha256] = "val"
        for image in pool[validation_count:]:
            assigned[image.sha256] = "train"
    # With only one image per class, stratification cannot populate both sets.
    # Prefer a negative validation example while retaining a positive for training.
    if not has_val and "val" not in assigned.values():
        train = [image for image in ordered if assigned[image.sha256] == "train"]
        if len(train) >= 2:
            candidate = next(
                (image for image in train if image.annotation.label is ImageLabel.GOOD),
                train[0],
            )
            assigned[candidate.sha256] = "val"
    items = tuple(
        SplitItem(image, assigned[image.sha256])
        for image in sorted(unique.values(), key=lambda item: item.sha256)
    )
    counts = Counter(item.split for item in items)
    if not counts["train"] or not counts["val"]:
        raise ValueError(
            "Für Training und Validation werden getrennte Bilder benötigt. Bitte weitere Bilder bestätigen."
        )
    if not any(
        item.split == "train" and item.image.annotation.label is ImageLabel.BAD
        for item in items
    ):
        raise ValueError(
            "Im Training fehlt ein bestätigtes Ausschuss-Bild mit Defektbox."
        )
    warnings = []
    if len(items) < 30:
        warnings.append(
            "Sehr kleiner Datensatz: Ergebnisse sind nur ein Funktionsnachweis, keine belastbare Qualitätsbewertung."
        )
    label_counts = Counter(item.image.annotation.label for item in items)
    if min(label_counts[ImageLabel.GOOD], label_counts[ImageLabel.BAD]) * 5 < len(
        items
    ):
        warnings.append("Starke Unwucht zwischen Fehlerfrei und Ausschuss.")
    for split in ("train", "val", "test"):
        labels = {item.image.annotation.label for item in items if item.split == split}
        if labels and labels != {ImageLabel.GOOD, ImageLabel.BAD}:
            warnings.append(
                f"{split}: Nicht beide Bildklassen vertreten; bildbasierte Metriken sind nur eingeschränkt aussagekräftig."
            )
    if not counts["test"]:
        warnings.append(
            "Kein separater Test-Split vorhanden. Validation dient der Modellauswahl und ersetzt keinen unabhängigen Test."
        )
    if duplicates:
        warnings.append(
            f"{duplicates} SHA-Dubletten wurden vor der Aufteilung zusammengefasst."
        )
    return SplitPlan(items, tuple(warnings), duplicates)
