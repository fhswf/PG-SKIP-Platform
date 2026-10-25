"""Bounded MVTec AD Screw conversion to reviewed, single-class YOLO detection.

The supervised 70/15/15 split is stratified by defect kind with seed 42.
It is deliberately different from the original anomaly-detection benchmark.
One enclosing box covers every foreground pixel of a defect mask.
"""

from __future__ import annotations

import hashlib
import json
import lzma
import re
import tarfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from PIL import Image

from vision_workbench.core.errors import ImportValidationError
from vision_workbench.datasets.image_validation import validate_image
from vision_workbench.datasets.limits import ImportLimits

SCREW_SOURCE = "https://www.mvtec.com/research-teaching/datasets/mvtec-ad"
SCREW_URL = "https://www.mydrive.ch/shares/150461/242f454cc6385e5693c4fd4b94567d1e/download/420938130-1629960389/screw.tar.xz"
DEFECTS = frozenset(
    {"manipulated_front", "scratch_head", "scratch_neck", "thread_side", "thread_top"}
)
SPLIT_SEED = 42


def _invalid(message: str) -> ImportValidationError:
    return ImportValidationError("MVTec-Schrauben: " + message)


def _expand(source: Path, destination: Path, limits: ImportLimits) -> None:
    decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=128 * 1024 * 1024)
    total = 0
    cap = limits.max_total_bytes + limits.max_archive_entries * 2048
    with source.open("rb") as reader, destination.open("xb") as writer:
        while True:
            data = reader.read(64 * 1024) if decoder.needs_input else b""
            if decoder.needs_input and not data:
                raise _invalid("Das XZ-Archiv ist unvollständig.")
            block = decoder.decompress(
                data, max_length=min(1024 * 1024, cap - total + 1)
            )
            total += len(block)
            if total > cap:
                raise _invalid("Das entpackte Archiv überschreitet das Größenlimit.")
            writer.write(block)
            if decoder.eof:
                if decoder.unused_data or reader.read(1):
                    raise _invalid("Zusätzliche XZ-Daten sind nicht erlaubt.")
                break


def _read_members(
    source: Path, directory: Path, limits: ImportLimits
) -> dict[str, Path]:
    entries = {}
    seen = set()
    total = 0
    with tarfile.open(source, mode="r:") as archive:
        for index, member in enumerate(archive, start=1):
            name = member.name.rstrip("/")
            path = PurePosixPath(name)
            if index > limits.max_archive_entries:
                raise _invalid("Zu viele Archiveinträge.")
            if (
                path.is_absolute()
                or ".." in path.parts
                or "\\" in name
                or ":" in name
                or not name.startswith("screw")
                or name != path.as_posix()
                or name in seen
            ):
                raise _invalid("Ungültiger oder doppelter Archivpfad.")
            seen.add(name)
            if member.isdir():
                if path.parts[0] != "screw":
                    raise _invalid("Nur die Schrauben-Kategorie ist erlaubt.")
                continue
            if not member.isfile() or member.sparse is not None:
                raise _invalid("Links und Spezialdateien sind nicht erlaubt.")
            if not 0 <= member.size <= limits.max_file_bytes:
                raise _invalid("Eine Datei überschreitet das Größenlimit.")
            total += member.size
            if total > limits.max_total_bytes or len(entries) >= limits.max_files:
                raise _invalid("Das Importbudget ist ausgeschöpft.")
            metadata = name in {"screw/readme.txt", "screw/license.txt"}
            image = re.fullmatch(r"screw/(train|test)/(good|[a-z_]+)/[0-9]+\.png", name)
            mask = re.fullmatch(r"screw/ground_truth/([a-z_]+)/[0-9]+_mask\.png", name)
            if not metadata and not image and not mask:
                raise _invalid("Das Archiv entspricht nicht dem MVTec-Screw-Format.")
            target = directory / str(index)
            stream = archive.extractfile(member)
            if stream is None:
                raise _invalid("Eine Archivdatei ist nicht lesbar.")
            with stream, target.open("xb") as writer:
                remaining = member.size
                while remaining:
                    block = stream.read(min(64 * 1024, remaining))
                    if not block:
                        raise _invalid("Eine Archivdatei ist unvollständig.")
                    writer.write(block)
                    remaining -= len(block)
            entries[name] = target
    return entries


def convert_screw_archive(
    source: Path, destination: Path, *, limits: ImportLimits | None = None
) -> dict:
    """Write a deterministic YOLO ZIP without extracting any user-selected path."""
    limits = limits or ImportLimits()
    if not 0 < source.stat().st_size <= limits.max_upload_bytes:
        raise _invalid("Das Uploadlimit ist überschritten.")
    try:
        with TemporaryDirectory(
            prefix="screw-convert-", dir=destination.parent
        ) as temporary:
            directory = Path(temporary)
            raw_tar = directory / "archive.tar"
            _expand(source, raw_tar, limits)
            entries = _read_members(raw_tar, directory, limits)
            groups = defaultdict(list)
            records = []
            used_masks = set()
            seen_sha = set()
            for name, image_path in sorted(entries.items()):
                parts = PurePosixPath(name).parts
                if len(parts) != 4 or parts[1] not in {"train", "test"}:
                    continue
                category = parts[2]
                if category not in DEFECTS | {"good"} or (
                    parts[1] == "train" and category != "good"
                ):
                    raise _invalid(
                        "Unbekannte Fehlerart oder ungültiger Originalsplit."
                    )
                image = validate_image(image_path, name, limits=limits)
                if image.media_type != "image/png" or image.orientation != 1:
                    raise _invalid("Es werden ungedrehte PNG-Bilder erwartet.")
                if image.sha256 in seen_sha:
                    raise _invalid(
                        "Doppelte Bildinhalte würden die Splittrennung verfälschen."
                    )
                seen_sha.add(image.sha256)
                label = ""
                if category != "good":
                    mask_name = (
                        f"screw/ground_truth/{category}/{Path(parts[3]).stem}_mask.png"
                    )
                    if mask_name not in entries:
                        raise _invalid("Zu einem Ausschussbild fehlt die Defektmaske.")
                    used_masks.add(mask_name)
                    with Image.open(entries[mask_name]) as mask:
                        if (
                            mask.format != "PNG"
                            or mask.mode not in {"1", "L"}
                            or mask.size != (image.width, image.height)
                        ):
                            raise _invalid(
                                "Maske und Bild müssen passende binäre PNG-Abmessungen haben."
                            )
                        if mask.getexif().get(274, 1) != 1:
                            raise _invalid("Gedrehte Masken sind nicht erlaubt.")
                        colors = mask.getcolors(3)
                        if colors is None or not (
                            {value for _, value in colors}.issubset({0, 1})
                            or {value for _, value in colors}.issubset({0, 255})
                        ):
                            raise _invalid("Die Maske muss binäre Werte enthalten.")
                        box = mask.getbbox()
                        if box is None:
                            raise _invalid("Eine Ausschussmaske enthält keinen Defekt.")
                    x0, y0, x1, y1 = box
                    label = f"0 {(x0 + x1) / (2 * image.width):.10f} {(y0 + y1) / (2 * image.height):.10f} {(x1 - x0) / image.width:.10f} {(y1 - y0) / image.height:.10f}\n"
                record = {
                    "original": name,
                    "category": category,
                    "sha256": image.sha256,
                    "label": label,
                    "file": image_path,
                }
                groups[category].append(record)
                records.append(record)
            masks = {name for name in entries if "/ground_truth/" in name}
            if (
                masks != used_masks
                or not records
                or "good" not in groups
                or not (DEFECTS & groups.keys())
            ):
                raise _invalid(
                    "Unvollständige Bild-/Maskenpaare oder fehlende Gut-/Ausschussbilder."
                )
            for category, group in groups.items():
                if len(group) < 3:
                    raise _invalid(
                        "Jede enthaltene Kategorie benötigt mindestens drei Bilder für getrennte Splits."
                    )
                ordered = sorted(
                    group,
                    key=lambda item: hashlib.sha256(
                        f"{SPLIT_SEED}:{item['original']}".encode()
                    ).hexdigest(),
                )
                train = max(1, min(len(group) - 2, round(len(group) * 0.70)))
                val = max(1, min(len(group) - train - 1, round(len(group) * 0.15)))
                for index, record in enumerate(ordered):
                    record["split"] = (
                        "train"
                        if index < train
                        else "val"
                        if index < train + val
                        else "test"
                    )
            with source.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            metadata = {
                "dataset": "MVTec AD Screw",
                "source": SCREW_SOURCE,
                "license": "CC BY-NC-SA-4.0",
                "archive_sha256": digest,
                "split_seed": SPLIT_SEED,
                "split_policy": "supervised-stratified-70-15-15-v1",
                "original_benchmark_split": False,
                "mask_policy": "one enclosing box per image",
                "images": len(records),
                "good": len(groups["good"]),
                "bad": len(records) - len(groups["good"]),
                "splits": dict(Counter(record["split"] for record in records)),
                "members": [
                    {
                        key: value
                        for key, value in record.items()
                        if key not in {"file", "label"}
                    }
                    for record in records
                ],
            }
            with ZipFile(destination, "w", compression=ZIP_STORED) as output:
                output.writestr(
                    ZipInfo("data.yaml"),
                    "path: .\ntrain: train/images\nval: val/images\ntest: test/images\nnames:\n  0: defect\n",
                )
                for record in records:
                    stem = (
                        record["original"]
                        .removeprefix("screw/")
                        .removesuffix(".png")
                        .replace("/", "_")
                    )
                    output.writestr(
                        ZipInfo(f"{record['split']}/images/{stem}.png"),
                        record["file"].read_bytes(),
                    )
                    output.writestr(
                        ZipInfo(f"{record['split']}/labels/{stem}.txt"), record["label"]
                    )
                output.writestr(
                    ZipInfo("screw-provenance.json"),
                    json.dumps(metadata, sort_keys=True, ensure_ascii=False),
                )
                for name in ("screw/license.txt", "screw/readme.txt"):
                    if name in entries:
                        output.writestr(ZipInfo(name), entries[name].read_bytes())
            if destination.stat().st_size > limits.max_upload_bytes:
                destination.unlink()
                raise _invalid("Die konvertierte ZIP überschreitet das Uploadlimit.")
            return metadata
    except (
        lzma.LZMAError,
        tarfile.TarError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ):
        raise _invalid(
            "Das Schraubenarchiv konnte nicht sicher gelesen werden."
        ) from None
