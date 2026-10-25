"""Explicit, bounded dataset interpretation after safe archive extraction."""

import csv
import io
from dataclasses import dataclass, replace
from pathlib import PurePosixPath

from vision_workbench.core.domain import Annotation, Box, ImageLabel
from vision_workbench.core.errors import ImportValidationError
from vision_workbench.datasets.formats.mask_pairs import _annotation, inspect_mask_pairs
from vision_workbench.datasets.formats.yolo import (
    YoloDataset,
    YoloImage,
    YoloIssue,
    inspect_yolo_dataset,
)


@dataclass(frozen=True)
class ImportOptions:
    mode: str = "auto"
    image_root: str = ""
    mask_root: str = ""
    mask_suffix: str = "_mask"
    good_folders: tuple[str, ...] = ("good", "ok", "fehlerfrei")
    bad_folders: tuple[str, ...] = ("bad", "defect", "ausschuss")
    annotation_file: str = ""
    image_column: str = "filename"
    label_column: str = "label"
    box_columns: tuple[str, ...] = ()
    coordinates: str = "normalized"
    delimiter: str = ","
    missing_good: bool = False

    def __post_init__(self):
        if self.mode not in {
            "auto",
            "images",
            "folders",
            "yolo",
            "masks",
            "mvtec",
            "csv",
        }:
            raise ImportValidationError("Unbekanntes Importverfahren.")
        for value in (self.image_root, self.mask_root, self.annotation_file):
            safe_path(value)
        if self.coordinates not in {"normalized", "pixels"} or self.delimiter not in {
            ",",
            ";",
            "\t",
        }:
            raise ImportValidationError("Ungültige CSV-Einstellungen.")
        if len(self.box_columns) not in {0, 4} or type(self.missing_good) is not bool:
            raise ImportValidationError("Vier Boxspalten oder keine angeben.")
        if any(c in self.mask_suffix for c in "/\\:") or len(self.mask_suffix) > 64:
            raise ImportValidationError("Ungültiges Maskensuffix.")
        good, bad = (
            set(map(str.casefold, self.good_folders)),
            set(map(str.casefold, self.bad_folders)),
        )
        if good & bad or any(not s or "/" in s or "\\" in s for s in good | bad):
            raise ImportValidationError(
                "Gut- und Ausschussnamen müssen eindeutig sein."
            )


def safe_path(value):
    if (
        not isinstance(value, str)
        or len(value) > 1024
        or "\\" in value
        or ":" in value
        or value.startswith("/")
        or ".." in value.split("/")
        or any(ord(c) < 32 for c in value)
    ):
        raise ImportValidationError("Nur sichere relative Archivpfade sind erlaubt.")
    return value.strip("/")


def folder_label(name, options):
    parts = {p.casefold() for p in PurePosixPath(name).parts[:-1]}
    good = bool(parts & set(map(str.casefold, options.good_folders)))
    bad = bool(parts & set(map(str.casefold, options.bad_folders)))
    if good and bad:
        raise ImportValidationError(
            "Widersprüchliche Gut-/Ausschussordner im Bildpfad."
        )
    return ImageLabel.GOOD if good else ImageLabel.BAD if bad else None


def _images(entries, options):
    prefix = options.image_root.strip("/")
    mask = options.mask_root.strip("/")
    return [
        e
        for e in entries
        if PurePosixPath(e.relative_path).suffix.lower() in {".png", ".jpg", ".jpeg"}
        and (not prefix or e.relative_path.startswith(prefix + "/"))
        and not (mask and e.relative_path.startswith(mask + "/"))
    ]


def inspect_dataset(entries, options, limits):
    if options.mode in {"images", "folders"}:
        return YoloDataset(
            tuple(
                YoloImage(e.relative_path, Annotation(ImageLabel.UNLABELED), None)
                for e in _images(entries, options)
            ),
            (),
            "selected images",
        )
    if options.mode in {"auto", "yolo"}:
        chosen = entries
        if options.annotation_file:
            chosen = tuple(
                e
                for e in entries
                if PurePosixPath(e.relative_path).name.lower()
                not in {"data.yaml", "data.yml", "dataset.yaml", "dataset.yml"}
                or e.relative_path == options.annotation_file
            )
        dataset = inspect_yolo_dataset(chosen, limits=limits)
        if dataset is not None:
            if options.mode == "auto" and any(
                "ground_truth" in PurePosixPath(e.relative_path).parts
                or e.relative_path.endswith("_GT.png")
                for e in entries
            ):
                raise ImportValidationError(
                    "Gemischte Annotationen: YOLO oder Masken ausdrücklich auswählen."
                )
            images = tuple(
                replace(
                    i,
                    annotation=Annotation(ImageLabel.UNLABELED),
                    warnings=("Labeldatei fehlt; Bild bleibt ungelabelt.",),
                )
                if not options.missing_good
                and any("Labeldatei fehlt" in w for w in i.warnings)
                else i
                for i in dataset.images
            )
            return replace(dataset, images=images)
        if options.mode == "yolo":
            raise ImportValidationError("Keine passende YOLO-Konfiguration gefunden.")
    if options.mode == "auto":
        if any("ground_truth" in PurePosixPath(e.relative_path).parts for e in entries):
            return _masks(entries, replace(options, mode="mvtec"), limits)
        return inspect_mask_pairs(entries, limits=limits)
    if options.mode in {"masks", "mvtec"}:
        return _masks(entries, options, limits)
    return _csv(entries, options, limits)


def _masks(entries, options, limits):
    indexed = {e.relative_path: e for e in entries}
    records, issues, consumed = [], [], set()
    total = count = 0
    if options.mode == "mvtec":
        # ground_truth/<category>/<id>_mask.png
        roots = {
            str(PurePosixPath(e.relative_path).parents[2])
            for e in entries
            if len(PurePosixPath(e.relative_path).parts) >= 4
            and PurePosixPath(e.relative_path).parts[-3] == "ground_truth"
        }
        if len(roots) != 1:
            raise ImportValidationError(
                "MVTec benötigt genau eine ground_truth-Struktur."
            )
        dataset_root = next(iter(roots))
        image_entries = [
            e
            for e in entries
            if e.relative_path.startswith(dataset_root + "/")
            and len(PurePosixPath(e.relative_path).parts)
            == len(PurePosixPath(dataset_root).parts) + 3
            and PurePosixPath(e.relative_path).parts[-3] in {"train", "test", "val"}
            and PurePosixPath(e.relative_path).suffix.lower()
            in {".png", ".jpg", ".jpeg"}
        ]
    else:
        if not options.mask_root:
            raise ImportValidationError("Maskenordner angeben.")
        image_entries = _images(entries, options)
    for e in image_entries:
        path = PurePosixPath(e.relative_path)
        consumed.add(e.relative_path)
        split = None
        if options.mode == "mvtec":
            category = path.parent.name
            if category == "good":
                records.append(
                    YoloImage(e.relative_path, Annotation(ImageLabel.GOOD), None)
                )
                continue
            mask_name = f"{dataset_root}/ground_truth/{category}/{path.stem}_mask.png"
        else:
            relative = (
                path.relative_to(options.image_root) if options.image_root else path
            )
            mask_name = str(
                PurePosixPath(options.mask_root)
                / relative.with_name(relative.stem + options.mask_suffix + ".png")
            )
        if mask_name not in indexed:
            records.append(
                YoloImage(
                    e.relative_path,
                    Annotation(
                        ImageLabel.GOOD
                        if options.missing_good
                        else ImageLabel.UNLABELED
                    ),
                    split,
                    ("Maske fehlt; Zuordnung ausdrücklich prüfen.",),
                )
            )
            continue
        mask = indexed[mask_name]
        consumed.add(mask_name)
        total += mask.size_bytes
        if total > limits.max_annotation_bytes:
            raise ImportValidationError("Masken überschreiten das Annotationsbudget.")
        try:
            annotation = _annotation(e, mask, limits, allow_jpeg=True)
        except ImportValidationError as exc:
            issues.append(YoloIssue(e.relative_path, str(exc)))
            continue
        count += len(annotation.boxes)
        if count > limits.max_annotation_boxes:
            raise ImportValidationError("Zu viele Fehlerboxen.")
        records.append(
            YoloImage(
                e.relative_path,
                annotation,
                split,
                (
                    "Eine umschließende Box je Maske; bitte prüfen. Splits werden neu erstellt.",
                ),
            )
        )
    if not records:
        raise ImportValidationError(
            "Keine passenden Bilder für die Maskenzuordnung gefunden."
        )
    issues.extend(
        YoloIssue(e.relative_path, "Nicht als Trainingsbild verwendet.")
        for e in entries
        if e.relative_path not in consumed
    )
    return YoloDataset(tuple(records), tuple(issues), "mask mapping", total, count)


def _csv(entries, options, limits):
    indexed = {e.relative_path: e for e in entries}
    entry = indexed.get(options.annotation_file)
    if (
        entry is None
        or not entry.relative_path.lower().endswith(".csv")
        or entry.size_bytes > min(limits.max_annotation_bytes, 4 * 1024 * 1024)
    ):
        raise ImportValidationError(
            "Eine vorhandene CSV-Datei auswählen (maximal 4 MiB)."
        )
    try:
        text = entry.path.read_bytes().decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text), delimiter=options.delimiter)
        headers = reader.fieldnames or []
        required = (options.image_column, options.label_column, *options.box_columns)
        if len(set(headers)) != len(headers) or not all(c in headers for c in required):
            raise ValueError
        images = {e.relative_path: e for e in _images(entries, options)}
        grouped = {}
        rows = 0
        for row in reader:
            rows += 1
            if rows > limits.max_annotation_boxes + limits.max_files or None in row:
                raise ValueError
            name = safe_path(row[options.image_column].strip())
            if options.image_root:
                name = str(PurePosixPath(options.image_root) / name)
            if name not in images:
                raise ValueError
            label = row[options.label_column].strip().casefold()
            if label in set(map(str.casefold, options.good_folders)):
                label = ImageLabel.GOOD
            elif label in set(map(str.casefold, options.bad_folders)):
                label = ImageLabel.BAD
            else:
                raise ValueError
            previous, boxes = grouped.setdefault(name, (label, []))
            if previous != label:
                raise ValueError
            values = [row[c].strip() for c in options.box_columns]
            if any(values):
                if not all(values) or label is ImageLabel.GOOD:
                    raise ValueError
                coords = [float(v) for v in values]
                if options.coordinates == "pixels":
                    from PIL import Image

                    with Image.open(images[name].path) as image:
                        width, height = image.size
                    coords = [
                        v / (width if i % 2 == 0 else height)
                        for i, v in enumerate(coords)
                    ]
                boxes.append(Box(*coords))
                if len(boxes) > 1000:
                    raise ValueError
        count = sum(len(boxes) for _, boxes in grouped.values())
        if count > limits.max_annotation_boxes:
            raise ValueError
        records = tuple(
            YoloImage(
                name,
                Annotation(
                    *grouped.get(
                        name,
                        (
                            ImageLabel.GOOD
                            if options.missing_good
                            else ImageLabel.UNLABELED,
                            (),
                        ),
                    )
                ),
                None,
            )
            for name in images
        )
        issues = tuple(
            YoloIssue(
                e.relative_path, "Metadaten oder Datei außerhalb der Bildauswahl."
            )
            for e in entries
            if e.relative_path not in images and e.relative_path != entry.relative_path
        )
        return YoloDataset(
            records, issues, entry.relative_path, entry.size_bytes, count
        )
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        UnicodeError,
        csv.Error,
        OSError,
    ):
        raise ImportValidationError(
            "CSV-Zuordnung ungültig: Bildpfade, Labels, Spalten und Boxkoordinaten prüfen."
        ) from None
