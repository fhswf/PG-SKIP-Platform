"""Inspect a safely extracted, bounded single-class YOLO detection dataset.

Only indexed archive members are used. Configuration paths are relative to the
YAML directory (and optional relative path); image-list entries are relative to
their list file. Parent paths, remote paths and absolute paths are excluded.
Labels map the last exact images directory component to labels.
"""

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, DecimalException, localcontext
from pathlib import PurePosixPath

import yaml
from yaml.events import AliasEvent
from yaml.nodes import MappingNode

from vision_workbench.core.domain import Annotation, Box, ImageLabel
from vision_workbench.core.errors import ImportValidationError
from vision_workbench.datasets.archive import ArchiveEntry
from vision_workbench.datasets.limits import ImportLimits

_CONFIG_NAMES = {"data.yaml", "data.yml", "dataset.yaml", "dataset.yml"}
_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
_OTHER_IMAGE_SUFFIXES = {".bmp", ".webp", ".gif", ".tif", ".tiff", ".avif", ".heic"}
_MAX_YAML_BYTES = 64 * 1024
_MAX_YAML_NODES = 2048
_MAX_YAML_DEPTH = 16
_MAX_LABEL_BYTES = 1024 * 1024
_MAX_LABEL_ROWS = 1000
_MAX_LIST_BYTES = 1024 * 1024
_MAX_TOTAL_LIST_BYTES = 4 * 1024 * 1024
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?")
_ALLOWED_TAGS = {
    f"tag:yaml.org,2002:{name}"
    for name in ("null", "bool", "int", "float", "str", "seq", "map")
}


@dataclass(frozen=True)
class YoloImage:
    """Unconfirmed single-class proposal with archive-relative image and source split."""

    relative_path: str
    annotation: Annotation
    source_split: str | None
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class YoloIssue:
    """Safe dataset parsing rejection displayed in the import preview."""

    source_name: str
    message: str


@dataclass(frozen=True)
class YoloDataset:
    """Selected proposals, issues and cumulative annotation costs for the importer."""

    images: tuple[YoloImage, ...]
    issues: tuple[YoloIssue, ...]
    configuration: str
    label_bytes: int = 0
    box_count: int = 0


class _BoundedLoader(yaml.SafeLoader):
    def __init__(self, stream):
        super().__init__(stream)
        self._depth = 0
        self._nodes = 0

    def compose_node(self, parent, index):
        """Bound YAML depth/allocation and reject aliases before constructing metadata."""
        event = self.peek_event()
        if isinstance(event, AliasEvent) or getattr(event, "anchor", None) is not None:
            raise ImportValidationError("YAML-Anker und Aliase sind nicht erlaubt.")
        self._nodes += 1
        self._depth += 1
        try:
            if self._nodes > _MAX_YAML_NODES or self._depth > _MAX_YAML_DEPTH:
                raise ImportValidationError("Die YOLO-Konfiguration ist zu komplex.")
            node = super().compose_node(parent, index)
            if node.tag not in _ALLOWED_TAGS:
                raise ImportValidationError("Dieser YAML-Datentyp ist nicht erlaubt.")
            return node
        finally:
            self._depth -= 1

    def construct_mapping(self, node, deep=False):
        """Reject duplicate or complex keys rather than silently overriding dataset settings."""
        if not isinstance(node, MappingNode):
            raise ImportValidationError("Die YOLO-Konfiguration ist ungueltig.")
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if type(key) not in (str, int) or key in result:
                raise ImportValidationError(
                    "YAML-Schluessel muessen eindeutig und einfache Werte sein."
                )
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def _read(entry: ArchiveEntry, maximum: int) -> bytes:
    if entry.size_bytes > maximum:
        raise ImportValidationError("Die YOLO-Metadatendatei ist zu gross.")
    try:
        with entry.path.open("rb") as source:
            value = source.read(maximum + 1)
    except OSError:
        raise ImportValidationError(
            "YOLO-Metadaten konnten nicht gelesen werden."
        ) from None
    if len(value) > maximum or len(value) != entry.size_bytes:
        raise ImportValidationError(
            "Die YOLO-Metadatendatei ist ungueltig oder zu gross."
        )
    return value


def _configuration(entry: ArchiveEntry) -> dict:
    try:
        value = yaml.load(_read(entry, _MAX_YAML_BYTES), Loader=_BoundedLoader)
    except (yaml.YAMLError, UnicodeError, ValueError, OverflowError) as exc:
        if isinstance(exc, ImportValidationError):
            raise
        raise ImportValidationError("Die YOLO-Konfiguration ist ungueltig.") from None
    if type(value) is not dict or not all(type(key) is str for key in value):
        raise ImportValidationError("Die YOLO-Konfiguration muss eine Zuordnung sein.")
    names = value.get("names")
    if type(names) is list:
        valid_names = names == ["defect"]
    elif type(names) is dict:
        valid_names = len(names) == 1 and next(iter(names), None) in (0, "0")
        valid_names = valid_names and next(iter(names.values()), None) == "defect"
    else:
        valid_names = False
    if not valid_names:
        raise ImportValidationError(
            "YOLO muss genau die Klasse 0 mit dem Namen defect enthalten."
        )
    if "nc" in value and (type(value["nc"]) is not int or value["nc"] != 1):
        raise ImportValidationError("YOLO muss genau eine Klasse enthalten.")
    if value.get("task", "detect") != "detect" or any(
        key in value for key in ("kpt_shape", "kpt_names", "flip_idx")
    ):
        raise ImportValidationError("Nur YOLO-Objekterkennung wird unterstuetzt.")
    return value


def _relative(base: str, value: object) -> str:
    try:
        encoded_length = len(value.encode("utf-8")) if type(value) is str else 0
    except UnicodeError:
        raise ImportValidationError(
            "YOLO-Pfade enthalten ungueltige Unicode-Zeichen."
        ) from None
    if (
        type(value) is not str
        or not value
        or encoded_length > 1024
        or value.startswith("/")
        or "\\" in value
        or ":" in value
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise ImportValidationError("YOLO-Pfade muessen sichere relative Pfade sein.")
    parts = unicodedata.normalize("NFC", value).split("/")
    if ".." in parts or any(not part for part in parts[:-1]):
        raise ImportValidationError("YOLO-Pfade duerfen keine Elternpfade enthalten.")
    parts = [part for part in parts if part not in ("", ".")]
    return "/".join(([base] if base else []) + parts)


def _label_path(image_path: str) -> str:
    parts = list(PurePosixPath(image_path).parts)
    positions = [i for i, part in enumerate(parts[:-1]) if part == "images"]
    if not positions:
        raise ImportValidationError(
            "YOLO-Bildpfade muessen einen Ordner mit dem Namen images enthalten."
        )
    parts[positions[-1]] = "labels"
    return str(PurePosixPath(*parts).with_suffix(".txt"))


@dataclass
class _Budget:
    rows: int = 0
    list_bytes: int = 0
    list_references: int = 0


def _number(token: str) -> Decimal:
    if len(token) > 128 or _DECIMAL.fullmatch(token) is None:
        raise ValueError
    value = Decimal(token)
    if not value.is_finite() or not 0 <= value <= 1:
        raise ValueError
    if value and value.adjusted() < -128:
        raise ValueError
    return value


def _annotation(
    entry: ArchiveEntry, budget: _Budget, limits: ImportLimits
) -> tuple[Annotation, tuple[str, ...]]:
    raw = _read(entry, _MAX_LABEL_BYTES)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        raise ImportValidationError(
            "Die YOLO-Labeldatei ist kein gueltiges UTF-8."
        ) from None
    rows = [row for row in text.splitlines() if row.strip()]
    budget.rows += len(rows)
    if budget.rows > limits.max_annotation_boxes:
        raise _GlobalBudgetError("Zu viele YOLO-Boxen im gesamten Import.")
    if len(rows) > _MAX_LABEL_ROWS:
        raise ImportValidationError("Eine YOLO-Labeldatei enthaelt zu viele Boxen.")
    boxes = set()
    duplicates = False
    try:
        with localcontext() as context:
            context.prec = 512
            for row in rows:
                tokens = row.split()
                if len(tokens) != 5 or tokens[0] != "0":
                    raise ValueError
                center_x, center_y, width, height = map(_number, tokens[1:])
                if width <= 0 or height <= 0:
                    raise ValueError
                coordinates = (
                    center_x - width / 2,
                    center_y - height / 2,
                    center_x + width / 2,
                    center_y + height / 2,
                )
                if any(not 0 <= coordinate <= 1 for coordinate in coordinates):
                    raise ValueError
                box = Box(*(float(coordinate) for coordinate in coordinates))
                if box in boxes:
                    duplicates = True
                boxes.add(box)
    except (ValueError, DecimalException, OverflowError):
        raise ImportValidationError(
            "Ungueltige YOLO-Box: erwartet werden Klasse 0 und vier "
            "normalisierte Werte fuer eine vollstaendig im Bild liegende Box."
        ) from None
    ordered = tuple(
        sorted(boxes, key=lambda box: (box.x_min, box.y_min, box.x_max, box.y_max))
    )
    warnings = ("Doppelte YOLO-Boxen wurden zusammengefasst.",) if duplicates else ()
    return Annotation(ImageLabel.BAD if ordered else ImageLabel.GOOD, ordered), warnings


class _GlobalBudgetError(ImportValidationError):
    pass


def _split_images(
    value: object,
    *,
    root: str,
    index: dict[str, ArchiveEntry],
    consumed: set[str],
    budget: _Budget,
    limits: ImportLimits,
    issues: list[YoloIssue],
) -> set[str]:
    values = value if type(value) is list else [value]
    result = set()
    for location in values:
        target = _relative(root, location)
        if target in index:
            if PurePosixPath(target).suffix.lower() != ".txt":
                raise ImportValidationError(
                    "YOLO-Splits muessen Ordner oder TXT-Bildlisten referenzieren."
                )
            entry = index[target]
            budget.list_bytes += entry.size_bytes
            if budget.list_bytes > _MAX_TOTAL_LIST_BYTES:
                raise ImportValidationError("YOLO-Bildlisten sind insgesamt zu gross.")
            try:
                lines = _read(entry, _MAX_LIST_BYTES).decode("utf-8-sig").splitlines()
            except UnicodeError:
                raise ImportValidationError(
                    "Die YOLO-Bildliste ist kein gueltiges UTF-8."
                ) from None
            consumed.add(target)
            base = str(PurePosixPath(target).parent)
            if base == ".":
                base = ""
            references = []
            for line in lines:
                if not line.strip():
                    continue
                budget.list_references += 1
                if budget.list_references > limits.max_archive_entries:
                    raise ImportValidationError("Zu viele Verweise in YOLO-Bildlisten.")
                reference = _relative(base, line.strip())
                if reference not in index:
                    raise ImportValidationError(
                        "Eine YOLO-Bildliste verweist auf eine fehlende Archivdatei."
                    )
                references.append(reference)
        else:
            prefix = f"{target}/" if target else ""
            references = [name for name in index if name.startswith(prefix)]
            if not references:
                raise ImportValidationError(
                    "Ein YOLO-Split verweist auf einen leeren oder fehlenden Ordner."
                )
        for name in references:
            if PurePosixPath(name).suffix.lower() in _IMAGE_SUFFIXES:
                result.add(name)
            elif target in index and name not in consumed:
                # Explicit list entries must be images. Directory scans defer
                # non-images until the consumed configuration/labels are known.
                issues.append(
                    YoloIssue(
                        name, "Die referenzierte Datei ist kein JPEG- oder PNG-Bild."
                    )
                )
                consumed.add(name)
    return result


def inspect_yolo_dataset(
    entries: tuple[ArchiveEntry, ...], *, limits: ImportLimits
) -> YoloDataset | None:
    """Return unconfirmed import proposals, or None for an ordinary image ZIP.

    Invalid configuration, path ambiguity or cumulative budget overruns abort the
    entire preview. An invalid individual label becomes an issue and its image
    receives no proposal. A missing label is a reviewable background proposal.
    """
    configurations = [
        entry
        for entry in entries
        if PurePosixPath(entry.relative_path).name.lower() in _CONFIG_NAMES
    ]
    if not configurations:
        return None
    if len(configurations) != 1:
        raise ImportValidationError(
            "Das Archiv muss genau eine YOLO-Konfiguration enthalten."
        )
    if len(entries) > limits.max_archive_entries:
        raise ImportValidationError("Zu viele Dateien im YOLO-Archiv.")
    index = {entry.relative_path: entry for entry in entries}
    if len(index) != len(entries):
        raise ImportValidationError("Das YOLO-Archiv enthaelt mehrdeutige Dateipfade.")
    configuration = configurations[0]
    settings = _configuration(configuration)
    root = str(PurePosixPath(configuration.relative_path).parent)
    if root == ".":
        root = ""
    if "path" in settings:
        root = _relative(root, settings["path"])
    consumed = {configuration.relative_path}
    issues = []
    assigned = {}
    budget = _Budget()
    for split in ("train", "val", "test"):
        value = settings.get(split)
        if value is None or value == "" or value == []:
            continue
        images = _split_images(
            value,
            root=root,
            index=index,
            consumed=consumed,
            budget=budget,
            limits=limits,
            issues=issues,
        )
        for name in sorted(images):
            if name in assigned:
                raise ImportValidationError(
                    "Ein YOLO-Bild darf nicht mehreren Splits zugeordnet sein."
                )
            assigned[name] = split
    if not assigned:
        raise ImportValidationError(
            "Die YOLO-Konfiguration waehlt keine JPEG- oder PNG-Bilder aus."
        )
    if len(assigned) > limits.max_files:
        raise ImportValidationError("Zu viele ausgewaehlte YOLO-Bilder.")
    labels = {}
    for name in assigned:
        label_path = _label_path(name)
        if label_path in labels:
            raise ImportValidationError(
                "Mehrere YOLO-Bilder wuerden dieselbe Labeldatei verwenden."
            )
        labels[label_path] = name
    label_bytes = sum(index[name].size_bytes for name in labels if name in index)
    if label_bytes > limits.max_annotation_bytes:
        raise ImportValidationError("YOLO-Labeldateien sind insgesamt zu gross.")
    proposals = []
    for label_path, image_path in labels.items():
        consumed.add(image_path)
        if label_path in index:
            consumed.add(label_path)
            try:
                annotation, warnings = _annotation(index[label_path], budget, limits)
            except _GlobalBudgetError:
                raise
            except ImportValidationError as exc:
                issues.append(YoloIssue(image_path, str(exc)))
                continue
        else:
            annotation = Annotation(ImageLabel.GOOD)
            warnings = (
                "Die Labeldatei fehlt. Das Bild wird als Fehlerfrei behandelt "
                "und muss vor der Bestaetigung geprueft werden.",
            )
        proposals.append(
            YoloImage(image_path, annotation, assigned[image_path], warnings)
        )
    for name in sorted(index):
        if name in consumed:
            continue
        path = PurePosixPath(name)
        if "labels" in path.parts[:-1] and path.suffix.lower() == ".txt":
            issues.append(
                YoloIssue(name, "Labeldatei ohne ausgewaehltes zugehoeriges Bild.")
            )
        elif path.suffix.lower() in _IMAGE_SUFFIXES | _OTHER_IMAGE_SUFFIXES:
            issues.append(
                YoloIssue(name, "Bild liegt ausserhalb der ausgewaehlten YOLO-Splits.")
            )
        else:
            issues.append(
                YoloIssue(name, "Diese Datei wird vom YOLO-Import nicht verwendet.")
            )
    return YoloDataset(
        tuple(proposals),
        tuple(
            sorted(set(issues), key=lambda issue: (issue.source_name, issue.message))
        ),
        configuration.relative_path,
        label_bytes=label_bytes,
        box_count=budget.rows,
    )
