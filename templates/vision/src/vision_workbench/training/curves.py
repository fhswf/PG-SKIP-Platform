"""Read completed epoch metrics without writing to the running training job."""

import csv
import io
from math import isfinite
from pathlib import Path

MAX_CSV_BYTES = 2 * 1024 * 1024
MAX_EPOCHS = 1000
QUALITY = {
    "metrics/precision(B)": "Precision",
    "metrics/recall(B)": "Recall",
    "metrics/mAP50(B)": "mAP@50",
    "metrics/mAP50-95(B)": "mAP@50–95",
}
F1_KEY = "metrics/f1(B)"
PRECISION_RECALL_F1 = {
    "metrics/precision(B)": "Precision",
    "metrics/recall(B)": "Recall",
    F1_KEY: "F1-Score",
}
MAP = {key: label for key, label in QUALITY.items() if "mAP" in label}
LOSSES = ("box_loss", "cls_loss", "l1_loss", "dfl_loss")
KEYS = {
    "epoch",
    *QUALITY,
    *(f"{split}/{loss}" for split in ("train", "val") for loss in LOSSES),
}


def _row(values):
    result = {}
    for key, value in values.items():
        if (
            not isinstance(key, str)
            or key.strip() not in KEYS
            or isinstance(value, bool)
        ):
            continue
        try:
            number = float(value)
        except (ValueError, TypeError, OverflowError):
            continue
        key = key.strip()
        if not isfinite(number):
            continue
        if key in QUALITY and not 0 <= number <= 1:
            continue
        if key.endswith("_loss") and number < 0:
            continue
        result[key] = number
    epoch = result.get("epoch", 0)
    if not 1 <= epoch <= MAX_EPOCHS or not epoch.is_integer():
        return None
    result["epoch"] = int(epoch)
    precision = result.get("metrics/precision(B)")
    recall = result.get("metrics/recall(B)")
    if precision is not None and recall is not None:
        denominator = precision + recall
        result[F1_KEY] = 2 * precision * recall / denominator if denominator else 0.0
    return result


def epoch_history(work_dir: Path, metrics: dict) -> list[dict]:
    """Prefer epoch CSV; tolerate a partial concurrent write and fall back to persisted metrics."""
    rows = []
    path = work_dir / "fit" / "results.csv"
    try:
        if not path.resolve().is_relative_to(work_dir.resolve()):
            raise OSError("Metrics path escapes run directory")
        with path.open("rb") as stream:
            raw = stream.read(MAX_CSV_BYTES + 1)
        if len(raw) > MAX_CSV_BYTES:
            raise ValueError("Metrics CSV exceeds read limit")
        # Ultralytics writes a newline after each epoch. Ignore a trailing partial row.
        end = raw.rfind(b"\n")
        text = raw[: end + 1].decode("utf-8-sig") if end >= 0 else ""
        reader = csv.DictReader(io.StringIO(text))
        for position, values in enumerate(reader):
            if position >= MAX_EPOCHS:
                break
            if None in values:
                continue
            row = _row(values)
            if row is not None:
                rows.append(row)
    except (OSError, ValueError, UnicodeError, csv.Error):
        rows = []
    if not rows:
        history = metrics.get("history", [])
        if isinstance(history, list):
            rows = [
                row
                for values in history[:MAX_EPOCHS]
                if isinstance(values, dict) and (row := _row(values)) is not None
            ]
    latest = metrics.get("latest")
    if isinstance(latest, dict):
        row = _row({**latest, "epoch": metrics.get("epoch")})
        if row is not None and row["epoch"] > max(
            (r["epoch"] for r in rows), default=0
        ):
            rows.append(row)
    # Last complete row wins; expose a strictly increasing epoch axis.
    return sorted({r["epoch"]: r for r in rows}.values(), key=lambda row: row["epoch"])


def chart_series(history, keys):
    """Preserve missing values as gaps instead of fabricating zero measurements."""
    return [
        {"Epoche": row["epoch"], **{label: row.get(key) for key, label in keys.items()}}
        for row in history
        if any(key in row for key in keys)
    ]
