"""Publish immutable YOLO datasets from confirmed project annotation revisions.

The labeling UI creates snapshots before queueing training. Jobs verify and copy
the selected version so later label edits cannot change their training input.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import __version__ as pillow_version

from vision_workbench.core.access import Principal, require_developer
from vision_workbench.datasets.limits import ImportLimits
from vision_workbench.datasets.pixels import export_png
from vision_workbench.datasets.splitting import SplitSettings, plan_split
from vision_workbench.infrastructure.storage_budget import StorageBudget
from vision_workbench.storage.paths import confined_path
from vision_workbench.storage.repository import Repository

MAX_IMAGES = 10_000
MAX_SNAPSHOT_BYTES = 8 * 1024**3
MAX_MANIFEST_BYTES = 16 * 1024**2
MAX_ARTIFACT_BYTES = 128 * 1024**2


@dataclass(frozen=True)
class DatasetVersion:
    """Content-addressed dataset identity stored independently of mutable annotations."""

    id: str
    project_id: str
    created_at: str
    image_count: int


@dataclass(frozen=True)
class VerifiedSnapshot:
    """Verified manifest and on-volume path handed to the isolated training job."""

    version: DatasetVersion
    path: Path
    manifest: dict


def _json(value: object) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _read(path: Path, maximum: int) -> bytes:
    """Bound snapshot artifact reads before parsing or checksum verification."""
    with path.open("rb") as source:
        data = source.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError("Eine Datensatzdatei überschreitet die erlaubte Größe.")
    return data


class SnapshotService:
    """UI/worker service publishing immutable snapshots and verifying all artifacts."""

    def __init__(self, repository: Repository):
        self.repository = repository
        self.data_dir = repository.database.path.parent

    def list_versions(
        self, project_id: str, *, actor: Principal
    ) -> tuple[DatasetVersion, ...]:
        """List persisted project snapshots for the training selector after authorization."""
        require_developer(actor)
        with self.repository.database.transaction() as connection:
            return tuple(
                DatasetVersion(**dict(row))
                for row in connection.execute(
                    "SELECT * FROM dataset_versions WHERE project_id = ? ORDER BY created_at DESC, id",
                    (project_id,),
                )
            )

    def _path(self, version: DatasetVersion) -> Path:
        if not re.fullmatch("[0-9a-f]{64}", version.id) or not re.fullmatch(
            "[0-9a-f]{32}", version.project_id
        ):
            raise ValueError("Ungültige Datensatz-Version.")
        path = confined_path(
            self.data_dir, Path("snapshots") / version.project_id / version.id
        )
        # Content-addressed filenames can exceed MAX_PATH in Windows checkouts.
        if os.name == "nt" and not str(path).startswith("\\\\?\\"):
            text = str(path)
            path = Path(
                "\\\\?\\UNC\\" + text[2:]
                if text.startswith("\\\\")
                else "\\\\?\\" + text
            )
        return path

    def verify(self, version_id: str, *, actor: Principal) -> VerifiedSnapshot:
        """Authorize and verify the manifest hash and every file before training uses it."""
        require_developer(actor)
        with self.repository.database.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM dataset_versions WHERE id = ?", (version_id,)
            ).fetchone()
        if row is None:
            raise KeyError("Datensatz-Version nicht gefunden.")
        version = DatasetVersion(**dict(row))
        path = self._path(version)
        return VerifiedSnapshot(version, path, self._verify_files(version, path))

    @staticmethod
    def _verify_files(version: DatasetVersion, path: Path) -> dict:
        """Reject changed, missing or extra snapshot files, including unsafe paths."""
        raw = _read(confined_path(path, Path("manifest.json")), MAX_MANIFEST_BYTES)
        if sha256(raw).hexdigest() != version.id:
            raise ValueError("Die Prüfsumme des Datensatz-Manifests stimmt nicht mehr.")
        manifest = json.loads(raw)
        if (
            manifest.get("schema") != 1
            or manifest.get("project_id") != version.project_id
            or len(manifest.get("images", [])) != version.image_count
        ):
            raise ValueError(
                "Das Datensatz-Manifest ist nicht mit der Version vereinbar."
            )
        expected = {"manifest.json"}
        total = len(raw)
        for artifact in manifest["artifacts"]:
            relative = artifact["path"]
            if relative in expected:
                raise ValueError("Doppelte Datensatzdatei im Manifest.")
            expected.add(relative)
            candidate = confined_path(path, Path(relative))
            data = _read(candidate, MAX_ARTIFACT_BYTES)
            total += len(data)
            if total > MAX_SNAPSHOT_BYTES:
                raise ValueError("Der Datensatz überschreitet die erlaubte Größe.")
            if (
                len(data) != artifact["bytes"]
                or sha256(data).hexdigest() != artifact["sha256"]
            ):
                raise ValueError(
                    "Eine Datensatzdatei wurde nach der Versionierung verändert."
                )
        found = set()
        for candidate in path.rglob("*"):
            confined_path(path, candidate.relative_to(path))
            if candidate.is_file():
                found.add(candidate.relative_to(path).as_posix())
            elif not candidate.is_dir():
                raise ValueError("Unbekannter Dateityp im Datensatz.")
        if found != expected:
            raise ValueError("Der Datensatz enthält zusätzliche oder fehlende Dateien.")
        return manifest

    def create(
        self, project_id: str, settings: SplitSettings, *, actor: Principal
    ) -> DatasetVersion:
        """Capture confirmed revisions, stage YOLO files and atomically publish their version."""
        require_developer(actor)
        # One SELECT captures all labels and revisions consistently. Later edits
        # remain allowed; they can never modify this captured training version.
        records = self.repository.training_images(project_id, actor=actor)
        if len(records) > MAX_IMAGES:
            raise ValueError(
                "Eine Datensatz-Version darf höchstens 10000 Bilder enthalten."
            )
        plan = plan_split(records, settings)
        capacity_remaining = StorageBudget(self.data_dir).report().free
        parent = confined_path(self.data_dir, Path("snapshots") / project_id)
        parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".building-", dir=parent) as temporary:
            staging = Path(temporary) / "dataset"
            staging.mkdir()
            artifacts = []
            images = []
            total = 0

            def write(relative: str, data: bytes) -> None:
                nonlocal total
                total += len(data)
                if total > capacity_remaining:
                    raise ValueError(
                        "Zu wenig Datenspeicher für die Datensatz-Version einschließlich 256 MiB Reserve."
                    )
                if total > MAX_SNAPSHOT_BYTES:
                    raise ValueError("Die Datensatz-Version überschreitet 8 GiB.")
                target = staging / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                artifacts.append(
                    {
                        "path": relative,
                        "sha256": sha256(data).hexdigest(),
                        "bytes": len(data),
                    }
                )

            for item in plan.items:
                record = item.image
                raw = _read(
                    confined_path(self.data_dir, record.relative_path),
                    ImportLimits().max_file_bytes,
                )
                if sha256(raw).hexdigest() != record.sha256:
                    raise ValueError("Ein gespeichertes Originalbild wurde verändert.")
                image_path = f"images/{item.split}/{record.sha256}.png"
                label_path = f"labels/{item.split}/{record.sha256}.txt"
                boxes = sorted(
                    record.annotation.boxes,
                    key=lambda box: (box.x_min, box.y_min, box.x_max, box.y_max),
                )
                labels = "".join(
                    "0 "
                    + " ".join(format(value, ".17g") for value in box.to_yolo())
                    + "\n"
                    for box in boxes
                )
                write(image_path, export_png(raw, record.width, record.height))
                write(label_path, labels.encode("ascii"))
                images.append(
                    {
                        "id": record.id,
                        "revision": record.revision,
                        "original_sha256": record.sha256,
                        "original_name": record.original_name,
                        "width": record.width,
                        "height": record.height,
                        "label": record.annotation.label.value,
                        "boxes": [asdict(box) for box in boxes],
                        "source_split": record.source_split,
                        "split": item.split,
                        "image_path": image_path,
                        "label_path": label_path,
                    }
                )
            config = "train: images/train\nval: images/val\n"
            if any(item.split == "test" for item in plan.items):
                config += "test: images/test\n"
            config += "nc: 1\nnames:\n  0: defect\n"
            write("data.yaml", config.encode("ascii"))
            manifest = {
                "schema": 1,
                "project_id": project_id,
                "split_algorithm": "vision-split-v1",
                "export_algorithm": "raw-pixels-rgb-white-png-v1",
                "pillow_version": pillow_version,
                "settings": asdict(settings),
                "counts": plan.counts,
                "warnings": list(plan.warnings),
                "duplicate_count": plan.duplicate_count,
                "images": images,
                "artifacts": artifacts,
            }
            manifest_bytes = _json(manifest)
            if len(manifest_bytes) > MAX_MANIFEST_BYTES or total + len(
                manifest_bytes
            ) > min(MAX_SNAPSHOT_BYTES, capacity_remaining):
                raise ValueError(
                    "Das Datensatz-Manifest überschreitet die erlaubte Größe."
                )
            (staging / "manifest.json").write_bytes(manifest_bytes)
            version = DatasetVersion(
                sha256(manifest_bytes).hexdigest(),
                project_id,
                datetime.now(timezone.utc).isoformat(),
                len(images),
            )
            destination = self._path(version)
            # The short database write lock serializes publishers. A crash after
            # rename leaves a complete orphan that a repeated create can reindex.
            with self.repository.database.transaction(write=True) as connection:
                existing = connection.execute(
                    "SELECT * FROM dataset_versions WHERE id = ?", (version.id,)
                ).fetchone()
                if destination.exists():
                    self._verify_files(version, destination)
                elif existing is not None:
                    raise ValueError(
                        "Die Dateien einer bestehenden Datensatz-Version fehlen."
                    )
                else:
                    staging.rename(destination)
                if existing is not None:
                    return DatasetVersion(**dict(existing))
                connection.execute(
                    "INSERT INTO dataset_versions(id, project_id, created_at, image_count) VALUES (?, ?, ?, ?)",
                    (
                        version.id,
                        version.project_id,
                        version.created_at,
                        version.image_count,
                    ),
                )
            return version
