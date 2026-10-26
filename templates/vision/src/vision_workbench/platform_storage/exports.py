"""Bounded, independently importable ZIP parts and authorized model downloads."""

import json
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile

from vision_workbench.core.access import require_developer
from vision_workbench.datasets.snapshots import SnapshotService
from vision_workbench.infrastructure.storage_budget import StorageBudget
from vision_workbench.ml.yolo_backend import file_sha256
from vision_workbench.storage.paths import confined_path
from vision_workbench.training.service import TrainingService

MAX_TRANSFER = 128 * 1024**2


@dataclass(frozen=True)
class ExportPart:
    members: tuple[str, ...]
    images: int
    estimated_bytes: int
    splits: tuple[str, ...]


def _plan(verified) -> tuple[ExportPart, ...]:
    artifacts = {a["path"]: a for a in verified.manifest["artifacts"]}
    manifest_bytes = (verified.path / "manifest.json").stat().st_size
    # Include complete provenance in every part, plus ZIP/config/header overhead.
    overhead = manifest_bytes + 64 * 1024
    groups = []
    for image in verified.manifest["images"]:
        names = (image["image_path"], image["label_path"])
        size = sum(
            artifacts[n]["bytes"] + len(n.encode("utf-8")) * 2 + 256 for n in names
        )
        if size + overhead > MAX_TRANSFER:
            raise ValueError(
                "Ein Bild-/Labelpaar ist zu groß für einen 128-MiB-Exportteil."
            )
        groups.append((names, size, image["split"]))
    parts = []
    names = []
    count = 0
    total = overhead
    splits = set()
    for pair, size, split in groups:
        if total + size > MAX_TRANSFER and count:
            parts.append(ExportPart(tuple(names), count, total, tuple(sorted(splits))))
            names = []
            count = 0
            total = overhead
            splits = set()
        names.extend(pair)
        count += 1
        total += size
        splits.add(split)
    if count:
        parts.append(ExportPart(tuple(names), count, total, tuple(sorted(splits))))
    return tuple(parts)


def dataset_export_plan(repository, version_id, actor) -> tuple[ExportPart, ...]:
    require_developer(actor)
    return _plan(SnapshotService(repository).verify(version_id, actor=actor))


@contextmanager
def dataset_export(repository, version_id, actor, *, part_index=0):
    require_developer(actor)
    verified = SnapshotService(repository).verify(version_id, actor=actor)
    parts = _plan(verified)
    if type(part_index) is not int or not 0 <= part_index < len(parts):
        raise ValueError("Ungültiger ZIP-Teil.")
    part = parts[part_index]
    StorageBudget(repository.database.path.parent).ensure(
        part.estimated_bytes, purpose="den ZIP-Exportteil"
    )
    staging = repository.database.path.parent / ".exports"
    staging.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="dataset-", dir=staging) as temporary:
        destination = Path(temporary) / "dataset.zip"
        with ZipFile(destination, "w", compression=ZIP_STORED) as archive:
            for name in ("manifest.json", *part.members):
                archive.write(confined_path(verified.path, Path(name)), name)
            if len(parts) == 1:
                archive.write(
                    confined_path(verified.path, Path("data.yaml")), "data.yaml"
                )
            else:
                config = "".join(f"{split}: images/{split}\n" for split in part.splits)
                archive.writestr("data.yaml", config + "nc: 1\nnames:\n  0: defect\n")
                archive.writestr(
                    "export-part.json",
                    json.dumps(
                        {
                            "snapshot": version_id,
                            "part": part_index + 1,
                            "parts": len(parts),
                            "images_in_part": part.images,
                            "manifest_scope": "Full original snapshot; import every ZIP part into the same project.",
                        }
                    ),
                )
        if destination.stat().st_size > MAX_TRANSFER:
            raise ValueError("ZIP-Teil überschreitet 128 MiB.")
        yield destination


def model_export(repository, model_id, actor):
    model = TrainingService(repository).get_model(model_id, actor=actor)
    source = confined_path(
        repository.database.path.parent, Path("runs") / model.run_id / "model.pt"
    )
    if (
        not source.is_file()
        or source.stat().st_size > MAX_TRANSFER
        or file_sha256(source) != model.weights_sha256
    ):
        raise ValueError(
            "Modellgewichte fehlen, wurden verändert oder überschreiten 128 MiB."
        )
    return source
