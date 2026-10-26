"""Project and annotation persistence, independent of Streamlit and YOLO.

The importer must validate image bytes and store their content-addressed file
before calling record_validated_image. This module indexes trusted metadata;
it does not itself implement an upload or download endpoint.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from vision_workbench.core.access import Principal, require_developer
from vision_workbench.core.domain import (
    Annotation,
    Box,
    ImageLabel,
    validate_for_training,
)
from vision_workbench.storage.database import Database


class AnnotationConflictError(ValueError):
    """A newer annotation must be loaded before saving again."""


class DuplicateConflictError(ValueError):
    """The same content has incompatible metadata, split, or annotations."""


@dataclass(frozen=True)
class Project:
    """Persistent project identity used to group images, snapshots and training runs."""

    id: str
    name: str
    created_at: str


@dataclass(frozen=True)
class ImageRecord:
    """Indexed original image plus the annotation revision used for optimistic saves."""

    id: str
    project_id: str
    sha256: str
    original_name: str
    media_type: str
    width: int
    height: int
    source_split: str | None
    created_at: str
    annotation: Annotation
    revision: int

    @property
    def relative_path(self) -> Path:
        """Derive the immutable object path from SHA and validated media type."""
        extension = "png" if self.media_type == "image/png" else "jpg"
        return Path("images") / self.sha256[:2] / f"{self.sha256}.{extension}"


@dataclass(frozen=True)
class ImageMetadata:
    """Index metadata; callers must validate and persist the actual image first.

    Supply initial_annotation only after the user explicitly approves the
    imported labels and boxes in the preview. Existing annotations are never
    overwritten; incompatible imported annotations reject the entire batch.
    initial_label_suggestion instead creates an unconfirmed draft for new images
    only. A duplicate always retains its existing annotation, even during races.
    """

    sha256: str
    original_name: str
    media_type: str
    width: int
    height: int
    source_split: str | None = None
    initial_annotation: Annotation | None = None
    initial_label_suggestion: ImageLabel | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.sha256, str) or not re.fullmatch(
            "[0-9a-f]{64}", self.sha256
        ):
            raise ValueError("SHA-256 muss als 64-stelliger Hexwert vorliegen.")
        if (
            not isinstance(self.original_name, str)
            or not 1 <= len(self.original_name) <= 255
            or self.original_name in {".", ".."}
            or any(character in self.original_name for character in "/\\:")
            or any(ord(character) < 32 for character in self.original_name)
        ):
            raise ValueError("Ein normalisierter Dateiname ist erforderlich.")
        if self.media_type not in {"image/jpeg", "image/png"}:
            raise ValueError("Nur JPEG und PNG werden unterstützt.")
        if any(
            type(value) is not int or value <= 0 for value in (self.width, self.height)
        ):
            raise ValueError("Bildabmessungen müssen positive Ganzzahlen sein.")
        if self.source_split not in {None, "train", "val", "test"}:
            raise ValueError("Unbekannter Dataset-Split.")
        if self.initial_annotation is not None:
            validate_for_training(self.initial_annotation)
        if self.initial_label_suggestion is not None:
            if (
                not isinstance(self.initial_label_suggestion, ImageLabel)
                or self.initial_label_suggestion is ImageLabel.UNLABELED
                or self.initial_annotation is not None
            ):
                raise ValueError(
                    "Ein eindeutiger, unbestätigter Labelvorschlag ist erforderlich."
                )


@dataclass(frozen=True)
class ImageRegistration:
    """Tell import callers whether content was indexed or matched an existing image."""

    image: ImageRecord
    duplicate: bool


_IMAGE_QUERY = """
    SELECT images.*, annotations.label, annotations.boxes_json,
           annotations.confirmed, annotations.revision
    FROM images JOIN annotations ON annotations.image_id = images.id
"""


def annotations_equivalent(left: Annotation, right: Annotation) -> bool:
    """Compare label, confirmation, and exact boxes irrespective of box order."""
    return (
        left.label == right.label
        and left.confirmed == right.confirmed
        and Counter(left.boxes) == Counter(right.boxes)
    )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _image(row: sqlite3.Row) -> ImageRecord:
    return ImageRecord(
        id=row["id"],
        project_id=row["project_id"],
        sha256=row["sha256"],
        original_name=row["original_name"],
        media_type=row["media_type"],
        width=row["width"],
        height=row["height"],
        source_split=row["source_split"],
        created_at=row["created_at"],
        annotation=Annotation(
            label=ImageLabel(row["label"]),
            boxes=tuple(Box(**box) for box in json.loads(row["boxes_json"])),
            confirmed=bool(row["confirmed"]),
        ),
        revision=row["revision"],
    )


class Repository:
    """UI/worker persistence boundary; each operation opens its own SQLite transaction."""

    def __init__(self, database: Database):
        self.database = database
        database.initialize()

    def create_project(self, name: str, *, actor: Principal) -> Project:
        """Authorize a developer and persist a validated project name."""
        require_developer(actor)
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
            raise ValueError("Projektname muss 1 bis 120 Zeichen enthalten.")
        project = Project(uuid4().hex, name.strip(), _now())
        with self.database.transaction(write=True) as connection:
            connection.execute(
                "INSERT INTO projects(id, name, created_at) VALUES (?, ?, ?)",
                (project.id, project.name, project.created_at),
            )
        return project

    def list_projects(self, *, actor: Principal) -> tuple[Project, ...]:
        """List dataset projects only after the developer access check."""
        require_developer(actor)
        with self.database.transaction() as connection:
            return tuple(
                Project(**dict(row))
                for row in connection.execute(
                    "SELECT * FROM projects ORDER BY created_at, id"
                )
            )

    def record_validated_image(
        self,
        project_id: str,
        *,
        sha256: str,
        original_name: str,
        media_type: str,
        width: int,
        height: int,
        source_split: str | None = None,
        initial_annotation: Annotation | None = None,
        actor: Principal,
    ) -> ImageRegistration:
        """Index one already-validated stored object via the atomic batch path."""
        require_developer(actor)
        metadata = ImageMetadata(
            sha256,
            original_name,
            media_type,
            width,
            height,
            source_split,
            initial_annotation,
        )
        return self.record_validated_images(project_id, (metadata,), actor=actor)[0]

    def record_validated_images(
        self,
        project_id: str,
        images: tuple[ImageMetadata, ...],
        *,
        actor: Principal,
    ) -> tuple[ImageRegistration, ...]:
        """Commit the entire batch atomically, preserving existing annotations."""
        require_developer(actor)
        images = tuple(images)
        if not all(isinstance(image, ImageMetadata) for image in images):
            raise ValueError("Ungültige Bildmetadaten.")
        with self.database.transaction(write=True) as connection:
            if (
                connection.execute(
                    "SELECT 1 FROM projects WHERE id = ?", (project_id,)
                ).fetchone()
                is None
            ):
                raise KeyError("Projekt nicht gefunden.")
            return tuple(
                self._record_image(connection, project_id, image) for image in images
            )

    @staticmethod
    def _record_image(
        connection: sqlite3.Connection,
        project_id: str,
        metadata: ImageMetadata,
    ) -> ImageRegistration:
        existing = connection.execute(
            _IMAGE_QUERY + " WHERE images.project_id = ? AND images.sha256 = ?",
            (project_id, metadata.sha256),
        ).fetchone()
        if existing is not None:
            record = _image(existing)
            if (
                record.width,
                record.height,
                record.media_type,
                record.source_split,
            ) != (
                metadata.width,
                metadata.height,
                metadata.media_type,
                metadata.source_split,
            ):
                raise DuplicateConflictError(
                    "Dieselbe SHA-256 besitzt andere Metadaten oder einen anderen Split."
                )
            if metadata.initial_annotation is not None:
                initial = metadata.initial_annotation
                if not annotations_equivalent(record.annotation, initial):
                    raise DuplicateConflictError(
                        "Dieselbe SHA-256 besitzt andere Annotationen."
                    )
            return ImageRegistration(record, duplicate=True)
        image_id, timestamp = uuid4().hex, _now()
        connection.execute(
            """INSERT INTO images
               (id, project_id, sha256, original_name, media_type, width, height,
                source_split, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                image_id,
                project_id,
                metadata.sha256,
                metadata.original_name,
                metadata.media_type,
                metadata.width,
                metadata.height,
                metadata.source_split,
                timestamp,
            ),
        )
        annotation = metadata.initial_annotation or Annotation(
            metadata.initial_label_suggestion or ImageLabel.UNLABELED
        )
        connection.execute(
            """INSERT INTO annotations
               (image_id, label, boxes_json, confirmed, revision, updated_at)
               VALUES (?, ?, ?, ?, 0, ?)""",
            (
                image_id,
                annotation.label.value,
                json.dumps([asdict(box) for box in annotation.boxes], allow_nan=False),
                int(annotation.confirmed),
                timestamp,
            ),
        )
        row = connection.execute(
            _IMAGE_QUERY + " WHERE images.id = ?", (image_id,)
        ).fetchone()
        return ImageRegistration(_image(row), duplicate=False)

    def get_image(self, image_id: str, *, actor: Principal) -> ImageRecord:
        """Load an image and its annotation revision for authorized dataset editing."""
        require_developer(actor)
        with self.database.transaction() as connection:
            row = connection.execute(
                _IMAGE_QUERY + " WHERE images.id = ?", (image_id,)
            ).fetchone()
            if row is None:
                raise KeyError("Bild nicht gefunden.")
            return _image(row)

    def list_images(
        self, project_id: str, *, actor: Principal, label: ImageLabel | None = None
    ) -> tuple[ImageRecord, ...]:
        """Read project images with their current revisions; never expose datasets to users."""
        require_developer(actor)
        with self.database.transaction() as connection:
            if (
                connection.execute(
                    "SELECT 1 FROM projects WHERE id = ?", (project_id,)
                ).fetchone()
                is None
            ):
                raise KeyError("Projekt nicht gefunden.")
            query = _IMAGE_QUERY + " WHERE images.project_id = ?"
            parameters = [project_id]
            if label is not None:
                query += " AND annotations.label = ?"
                parameters.append(ImageLabel(label).value)
            query += " ORDER BY images.created_at, images.id"
            return tuple(_image(row) for row in connection.execute(query, parameters))

    def save_annotation(
        self,
        image_id: str,
        annotation: Annotation,
        *,
        expected_revision: int,
        actor: Principal,
    ) -> ImageRecord:
        """CAS-save a developer edit; stale revisions fail without changing the annotation."""
        require_developer(actor)
        if not isinstance(annotation, Annotation):
            raise ValueError("Ungültige Annotation.")
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError("Eine gültige erwartete Revision ist erforderlich.")
        boxes = json.dumps([asdict(box) for box in annotation.boxes], allow_nan=False)
        with self.database.transaction(write=True) as connection:
            result = connection.execute(
                """UPDATE annotations SET label = ?, boxes_json = ?, confirmed = ?,
                   revision = revision + 1, updated_at = ?
                   WHERE image_id = ? AND revision = ?""",
                (
                    annotation.label.value,
                    boxes,
                    int(annotation.confirmed),
                    _now(),
                    image_id,
                    expected_revision,
                ),
            )
            if result.rowcount != 1:
                if (
                    connection.execute(
                        "SELECT 1 FROM images WHERE id = ?", (image_id,)
                    ).fetchone()
                    is None
                ):
                    raise KeyError("Bild nicht gefunden.")
                raise AnnotationConflictError(
                    "Das Bild wurde inzwischen bearbeitet. Bitte neu laden."
                )
            return _image(
                connection.execute(
                    _IMAGE_QUERY + " WHERE images.id = ?", (image_id,)
                ).fetchone()
            )

    def training_images(
        self, project_id: str, *, actor: Principal
    ) -> tuple[ImageRecord, ...]:
        """Capture project records and reject any draft/incomplete label before snapshotting."""
        images = self.list_images(project_id, actor=actor)
        if not images:
            raise ValueError("Das Projekt enthält keine Bilder.")
        for image in images:
            try:
                validate_for_training(image.annotation)
            except ValueError as exc:
                raise ValueError(f"Bild {image.id}: {exc}") from exc
        return images
