"""Local import preview and explicit, atomic metadata acceptance.

Only owned temporary directories are extracted. Original image bytes are kept
under a SHA-derived path; filenames supplied by uploads never select that path.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import BinaryIO, Iterable

from vision_workbench.core.access import Principal, require_developer
from vision_workbench.core.domain import Annotation, Box, ImageLabel
from vision_workbench.core.errors import ImportValidationError
from vision_workbench.datasets.formats.mask_pairs import inspect_mask_pairs
from vision_workbench.datasets.formats.mvtec_screw import (
    SCREW_SOURCE,
    SCREW_URL,
    convert_screw_archive,
)
from vision_workbench.datasets.formats.options import (
    ImportOptions,
    folder_label,
    inspect_dataset,
)
from vision_workbench.datasets.formats.yolo import inspect_yolo_dataset
from vision_workbench.datasets.image_validation import (
    ValidatedImage,
    normalize_filename,
    validate_image,
)
from vision_workbench.datasets.limits import ImportLimits
from vision_workbench.datasets.sources.huggingface import download_huggingface_archive
from vision_workbench.datasets.sources.kaggle import download_kaggle_archive
from vision_workbench.datasets.tar_archive import archive_kind, extract_archive
from vision_workbench.infrastructure.http.download import HTTPSDownloader
from vision_workbench.infrastructure.http.transport import DownloadLimits
from vision_workbench.infrastructure.storage_budget import StorageBudget
from vision_workbench.storage.repository import (
    DuplicateConflictError,
    ImageMetadata,
    ImageRecord,
    Repository,
    annotations_equivalent,
)


@dataclass(frozen=True)
class Upload:
    """Named binary input consumed by bounded import or isolated file inference."""

    name: str
    stream: BinaryIO


@dataclass(frozen=True)
class ImportIssue:
    """Sanitized rejection shown alongside valid files in an import preview."""

    source_name: str
    message: str


@dataclass(frozen=True)
class PreviewImage:
    """One display row with validation, provenance and reviewable label proposals."""

    source_name: str
    image: ValidatedImage
    duplicate: bool
    label: ImageLabel
    boxes: tuple[Box, ...] = ()
    source_split: str | None = None
    warnings: tuple[str, ...] = ()
    proposed: bool = False
    folder_suggestion: bool = False


@dataclass(frozen=True)
class ImportSummary:
    """Counts shown before the user explicitly accepts a prepared import."""

    files: int
    valid_images: int
    new_images: int
    duplicates: int
    rejected: int
    good: int
    bad: int
    unlabeled: int


@dataclass(frozen=True)
class ImportResult:
    """Committed image records and rejected inputs returned after batch acceptance."""

    images: tuple[ImageRecord, ...]
    added: int
    duplicates: int
    rejected: tuple[ImportIssue, ...]


@dataclass(frozen=True)
class _StagedImage:
    path: Path
    image: ValidatedImage
    metadata: ImageMetadata
    proposal: Annotation | None = None
    folder_label: ImageLabel | None = None


def _folder_label(source_name: str) -> ImageLabel | None:
    """Match complete ancestor names; a filename is never a label hint."""
    labels = {
        "good": ImageLabel.GOOD,
        "ok": ImageLabel.GOOD,
        "fehlerfrei": ImageLabel.GOOD,
        "bad": ImageLabel.BAD,
        "defect": ImageLabel.BAD,
        "ausschuss": ImageLabel.BAD,
    }
    found = {
        labels[part.casefold()]
        for part in PurePosixPath(source_name).parts[:-1]
        if part.casefold() in labels
    }
    if len(found) > 1:
        raise ImportValidationError(
            "Widersprüchliche Ordnernamen: Fehlerfrei und Ausschuss im selben Bildpfad."
        )
    return next(iter(found), None)


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _directory(path: Path) -> None:
    if _is_link(path):
        raise ImportValidationError(
            "Ein Speicherverzeichnis ist eine unzulässige Verknüpfung."
        )
    path.mkdir(mode=0o700, exist_ok=True)
    if not path.is_dir() or _is_link(path):
        raise ImportValidationError("Das Speicherverzeichnis ist nicht verfügbar.")


def _check_content(path: Path, image: ValidatedImage, limits: ImportLimits) -> None:
    if _is_link(path) or not path.is_file():
        raise ImportValidationError("Bilddaten fehlen oder sind keine reguläre Datei.")
    if path.stat().st_size != image.size_bytes:
        raise ImportValidationError("Bilddaten wurden nach der Prüfung verändert.")
    digest, total = hashlib.sha256(), 0
    with path.open("rb") as stream:
        while block := stream.read(min(64 * 1024, limits.max_file_bytes - total + 1)):
            total += len(block)
            if total > limits.max_file_bytes:
                raise ImportValidationError(
                    "Die Bilddatei überschreitet das Größenlimit."
                )
            digest.update(block)
    if total != image.size_bytes or digest.hexdigest() != image.sha256:
        raise ImportValidationError(
            "Bilddaten stimmen nicht mit der geprüften SHA-256 überein."
        )


def _merge_staged(
    previous: ImageRecord | None,
    staged: _StagedImage | None,
    incoming: _StagedImage,
) -> _StagedImage:
    """A generic duplicate cannot discard or override a dataset proposal."""
    if previous is not None and incoming.proposal is not None:
        if (
            previous.width,
            previous.height,
            previous.media_type,
            previous.source_split,
        ) != (
            incoming.metadata.width,
            incoming.metadata.height,
            incoming.metadata.media_type,
            incoming.metadata.source_split,
        ) or not annotations_equivalent(
            previous.annotation, replace(incoming.proposal, confirmed=True)
        ):
            raise DuplicateConflictError(
                "Eine Datensatz-Dublette widerspricht bereits gespeicherten Annotationen oder Splits."
            )
    if staged is None:
        return incoming
    if staged.proposal is not None and incoming.proposal is not None:
        if staged.metadata.source_split != incoming.metadata.source_split or not (
            annotations_equivalent(staged.proposal, incoming.proposal)
        ):
            raise DuplicateConflictError(
                "Dieselbe SHA-256 besitzt im Import widersprüchliche Labels oder Splits."
            )
    if staged.proposal is None and incoming.proposal is not None:
        return replace(
            staged,
            metadata=replace(
                staged.metadata, source_split=incoming.metadata.source_split
            ),
            proposal=incoming.proposal,
            folder_label=None,
        )
    if staged.proposal is None and incoming.folder_label is not None:
        if staged.folder_label not in (None, incoming.folder_label):
            raise DuplicateConflictError(
                "Dieselbe SHA-256 liegt in widersprüchlichen Fehlerfrei-/Ausschuss-Ordnern."
            )
        return replace(staged, folder_label=incoming.folder_label)
    return staged


class PreparedImport:
    """Keep this object server-side; use close() or a context manager on cancel."""

    def __init__(
        self,
        repository: Repository,
        project_id: str,
        owner: str,
        temporary: TemporaryDirectory,
        limits: ImportLimits,
        items: tuple[PreviewImage, ...],
        issues: tuple[ImportIssue, ...],
        files: tuple[_StagedImage, ...],
        files_seen: int,
    ):
        self._repository = repository
        self._project_id = project_id
        self._owner = owner
        self._temporary = temporary
        self._limits = limits
        self._files = files
        self._closed = False
        self.source_reference: str | None = None
        self.inventory: tuple[str, ...] = ()
        self.import_mode = "legacy"
        self.metadata_preview: dict[str, str] = {}
        self.detected_formats: tuple[str, ...] = ()
        self.items = items
        self.issues = issues
        self.summary = ImportSummary(
            files=files_seen,
            valid_images=len(items),
            new_images=sum(not item.duplicate for item in items),
            duplicates=sum(item.duplicate for item in items),
            rejected=len(issues),
            good=sum(item.label is ImageLabel.GOOD for item in items),
            bad=sum(item.label is ImageLabel.BAD for item in items),
            unlabeled=sum(item.label is ImageLabel.UNLABELED for item in items),
        )

    @property
    def requires_annotation_confirmation(self) -> bool:
        """Tell the UI whether imported labels require explicit approval before commit."""
        return any(
            staged.proposal is not None or staged.folder_label is not None
            for staged in self._files
        )

    def __enter__(self) -> PreparedImport:
        if self._closed:
            raise ImportValidationError("Diese Importvorschau ist bereits geschlossen.")
        return self

    def __exit__(self, *args) -> None:
        self.close()

    def close(self) -> None:
        """Discard only this preview's staging files on cancellation or completed commit."""
        if not self._closed:
            self._temporary.cleanup()
            self._closed = True

    def commit(
        self, *, actor: Principal, confirm_annotations: bool = False
    ) -> ImportResult:
        """Publish verified content and atomically index the owner-approved metadata batch."""
        require_developer(actor)
        if actor.subject != self._owner:
            raise PermissionError("Die Importvorschau gehört zu einer anderen Sitzung.")
        if self._closed:
            raise ImportValidationError("Diese Importvorschau ist bereits geschlossen.")
        if type(confirm_annotations) is not bool:
            raise ImportValidationError(
                "Die Labelbestätigung muss ausdrücklich erfolgen."
            )
        if self.requires_annotation_confirmation and not confirm_annotations:
            raise ImportValidationError(
                "Bitte die vorgeschlagenen Labels, Boxen und Splits vor der Übernahme bestätigen."
            )
        try:
            if not self._files:
                raise ImportValidationError(
                    "Es sind keine gültigen Bilder zur Übernahme vorhanden."
                )
            # Check every staged input before installing any object.
            for staged in self._files:
                _check_content(staged.path, staged.image, self._limits)
            root = self._repository.database.path.parent
            objects = root / "images"
            _directory(objects)
            for staged in self._files:
                prefix = objects / staged.image.sha256[:2]
                _directory(prefix)
                extension = "png" if staged.image.media_type == "image/png" else "jpg"
                destination = prefix / f"{staged.image.sha256}.{extension}"
                try:
                    # Same-filesystem hard links publish a complete file atomically
                    # and cannot overwrite an existing object during another import.
                    os.link(staged.path, destination)
                except FileExistsError:
                    _check_content(destination, staged.image, self._limits)
            registrations = self._repository.record_validated_images(
                self._project_id,
                tuple(
                    replace(
                        staged.metadata,
                        initial_annotation=replace(staged.proposal, confirmed=True)
                        if staged.proposal is not None
                        else None,
                        initial_label_suggestion=staged.folder_label
                        if staged.proposal is None
                        else None,
                    )
                    for staged in self._files
                ),
                actor=actor,
            )
            added = sum(not registration.duplicate for registration in registrations)
            return ImportResult(
                images=tuple(registration.image for registration in registrations),
                added=added,
                duplicates=len(self.items) - added,
                rejected=self.issues,
            )
        except (OSError, sqlite3.Error):
            # Never publish OS paths, decoder details or database contents to the UI.
            raise ImportValidationError(
                "Der Import konnte nicht sicher gespeichert werden."
            ) from None
        finally:
            # Published hard links remain valid. Unindexed objects after an IO/DB
            # failure may remain, but we must not delete files another import uses.
            self.close()


class ImportService:
    """UI-created coordinator for bounded staging, dataset inspection and owner approval."""

    def __init__(
        self,
        repository: Repository,
        *,
        limits: ImportLimits | None = None,
        download_limits: DownloadLimits | None = None,
    ):
        self.repository = repository
        self.limits = limits or ImportLimits()
        self._downloader = HTTPSDownloader(
            limits=download_limits or DownloadLimits(total_timeout=1800)
        )

    def prepare_kaggle(
        self,
        project_id: str,
        reference: str,
        *,
        actor: Principal,
        suggest_folder_labels: bool = False,
        options: ImportOptions | None = None,
    ) -> PreparedImport:
        """Download in an isolated SDK process, then reuse the ordinary import preview."""
        require_developer(actor)
        self.repository.list_images(project_id, actor=actor)
        staging_root = self.repository.database.path.parent / ".imports"
        try:
            _directory(staging_root)
            with download_kaggle_archive(
                reference,
                staging_root,
                max_bytes=StorageBudget(
                    self.repository.database.path.parent
                ).remote_limit(self.limits.max_upload_bytes),
            ) as archive:
                with archive.path.open("rb") as stream:
                    prepared = self.prepare(
                        project_id,
                        [Upload("kaggle.zip", stream)],
                        actor=actor,
                        _allow_zip64_sizes=True,
                        suggest_folder_labels=suggest_folder_labels,
                        options=options,
                    )
                prepared.source_reference = archive.reference
                return prepared
        except OSError:
            raise ImportValidationError(
                "Der Kaggle-Import konnte nicht sicher vorbereitet werden."
            ) from None

    def prepare_huggingface(
        self,
        project_id: str,
        reference: str,
        *,
        actor: Principal,
        selection: str = "",
        revision: str = "main",
        suggest_folder_labels: bool = False,
        options: ImportOptions | None = None,
    ) -> PreparedImport:
        """Authorize before anonymous Hub access and reuse the image/YOLO preview."""
        require_developer(actor)
        self.repository.list_images(project_id, actor=actor)
        staging_root = self.repository.database.path.parent / ".imports"
        try:
            _directory(staging_root)
            with download_huggingface_archive(
                reference,
                staging_root,
                limits=replace(
                    self.limits,
                    max_upload_bytes=StorageBudget(
                        self.repository.database.path.parent
                    ).remote_limit(self.limits.max_upload_bytes),
                ),
                selection=selection,
                revision=revision,
            ) as archive:
                with archive.path.open("rb") as stream:
                    prepared = self.prepare(
                        project_id,
                        [Upload("huggingface.zip", stream)],
                        actor=actor,
                        _allow_zip64_sizes=True,
                        suggest_folder_labels=suggest_folder_labels,
                        options=options,
                    )
                prepared.source_reference = archive.reference
                return prepared
        except OSError:
            raise ImportValidationError(
                "Der Hugging-Face-Import konnte nicht sicher vorbereitet werden."
            ) from None

    def prepare_screw(
        self,
        project_id: str,
        *,
        actor: Principal,
        upload: Upload | None = None,
    ) -> PreparedImport:
        """Use the local example or safely convert the original MVTec Screw tar.xz."""
        require_developer(actor)
        self.repository.list_images(project_id, actor=actor)
        data_dir = self.repository.database.path.parent
        cache = data_dir / "examples" / "mvtec-screw-yolo.zip"
        staging_root = data_dir / ".imports"
        _directory(staging_root)
        with TemporaryDirectory(prefix="screw-", dir=staging_root) as temporary:
            directory = Path(temporary)
            archive = cache
            if upload is not None or not cache.is_file():
                source = directory / "screw.tar.xz"

                def spool(stream):
                    maximum = StorageBudget(
                        self.repository.database.path.parent
                    ).remote_limit(self.limits.max_upload_bytes)
                    total = 0
                    with source.open("xb") as output:
                        while block := stream.read(min(64 * 1024, maximum - total + 1)):
                            if not isinstance(block, bytes):
                                raise ImportValidationError(
                                    "Das Schraubenarchiv muss Binärdaten enthalten."
                                )
                            total += len(block)
                            if total > maximum:
                                raise ImportValidationError(
                                    "Das Schraubenarchiv überschreitet das Upload- oder verfügbare Speicherbudget."
                                )
                            output.write(block)

                if upload is not None:
                    spool(upload.stream)
                else:
                    with self._downloader.open(
                        SCREW_URL,
                        max_bytes=StorageBudget(
                            self.repository.database.path.parent
                        ).remote_limit(self.limits.max_upload_bytes),
                    ) as stream:
                        spool(stream)
                archive = directory / "mvtec-screw-yolo.zip"
                conversion_budget = StorageBudget(
                    self.repository.database.path.parent
                ).remote_limit(self.limits.max_total_bytes)
                convert_screw_archive(
                    source,
                    archive,
                    limits=replace(self.limits, max_total_bytes=conversion_budget),
                )
            with archive.open("rb") as stream:
                prepared = self.prepare(
                    project_id, [Upload("mvtec-screw-yolo.zip", stream)], actor=actor
                )
            # License and provenance remain in the export, but are not rejected images.
            prepared.issues = tuple(
                issue
                for issue in prepared.issues
                if issue.source_name
                not in {
                    "screw-provenance.json",
                    "screw/license.txt",
                    "screw/readme.txt",
                }
            )
            prepared.summary = replace(prepared.summary, rejected=len(prepared.issues))
            prepared.source_reference = (
                f"{SCREW_SOURCE} · MVTec AD Screw · CC BY-NC-SA 4.0 · "
                "eigener überwachter 70/15/15-Split (Seed 42), kein Original-Benchmark; "
                "eine umschließende Box je Defektmaske."
            )
            return prepared

    def prepare_https(
        self,
        project_id: str,
        url: str,
        *,
        actor: Principal,
        suggest_folder_labels: bool = False,
        options: ImportOptions | None = None,
    ) -> PreparedImport:
        # Authorization and project existence must be checked before DNS/network.
        """Authorize before network access and stage a bounded, credential-free download."""
        require_developer(actor)
        self.repository.list_images(project_id, actor=actor)
        with self._downloader.open(
            url,
            max_bytes=StorageBudget(self.repository.database.path.parent).remote_limit(
                self.limits.max_upload_bytes
            ),
        ) as stream:
            # Never derive a persisted/displayed filename from a URL or headers.
            return self.prepare(
                project_id,
                [Upload("download", stream)],
                actor=actor,
                suggest_folder_labels=suggest_folder_labels,
                options=options,
            )

    def prepare(
        self,
        project_id: str,
        uploads: Iterable[Upload],
        *,
        actor: Principal,
        suggest_folder_labels: bool = False,
        options: ImportOptions | None = None,
        _allow_zip64_sizes: bool = False,
    ) -> PreparedImport:
        """Stage and validate a bounded batch; return an owner-bound preview without indexing it."""
        require_developer(actor)
        if not isinstance(suggest_folder_labels, bool):
            raise ImportValidationError(
                "Die Ordnerzuordnung muss explizit aktiviert werden."
            )
        if self.repository.database.path.parent.exists():
            StorageBudget(self.repository.database.path.parent).ensure(
                0, purpose="den Import"
            )
        existing = {
            image.sha256: image
            for image in self.repository.list_images(project_id, actor=actor)
        }
        temporary = None
        try:
            staging_root = self.repository.database.path.parent / ".imports"
            _directory(staging_root)
            temporary = TemporaryDirectory(prefix="preview-", dir=staging_root)
            root = Path(temporary.name)
            capacity_available = (
                StorageBudget(self.repository.database.path.parent).report().free
            )
            items, issues, staged_by_sha = [], [], {}
            input_bytes = payload_bytes = thumbnail_bytes = files_seen = (
                archive_members
            ) = 0
            annotation_bytes = annotation_boxes = 0
            inventory = []
            metadata_preview = {}
            detected_formats = []
            upload_count = 0
            for upload_count, upload in enumerate(uploads, start=1):
                if upload_count > self.limits.max_files:
                    raise ImportValidationError("Zu viele hochgeladene Dateien.")
                if (
                    not isinstance(upload, Upload)
                    or not isinstance(upload.name, str)
                    or not callable(getattr(upload.stream, "read", None))
                ):
                    raise ImportValidationError("Ungültige Upload-Eingabe.")
                name = normalize_filename(upload.name)
                source = root / f"upload-{upload_count}"
                size, is_archive = self._spool(
                    upload,
                    source,
                    input_bytes,
                    storage_remaining=max(
                        0,
                        capacity_available
                        - input_bytes
                        - payload_bytes
                        - thumbnail_bytes,
                    ),
                )
                input_bytes += size
                if is_archive:
                    remaining_files = self.limits.max_files - files_seen
                    remaining_members = (
                        self.limits.max_archive_entries - archive_members
                    )
                    remaining_bytes = (
                        self.limits.max_total_bytes - payload_bytes - thumbnail_bytes
                    )
                    if min(remaining_files, remaining_members, remaining_bytes) <= 0:
                        raise ImportValidationError(
                            "Das Importbudget ist ausgeschöpft."
                        )
                    StorageBudget(self.repository.database.path.parent).ensure(
                        min(size, remaining_bytes), purpose="die Importkopie"
                    )
                    archive = extract_archive(
                        source,
                        root / f"archive-{upload_count}",
                        allow_zip64_sizes=_allow_zip64_sizes,
                        name=name,
                        storage_root=self.repository.database.path.parent,
                        limits=replace(
                            self.limits,
                            max_files=remaining_files,
                            max_archive_entries=remaining_members,
                            max_total_bytes=remaining_bytes,
                        ),
                    )
                    source.unlink()
                    archive_members += archive.member_count
                    inventory.extend(entry.relative_path for entry in archive.entries)
                    for entry in archive.entries:
                        if len(metadata_preview) >= 20:
                            break
                        if PurePosixPath(entry.relative_path).suffix.lower() in {
                            ".csv",
                            ".yaml",
                            ".yml",
                        }:
                            with entry.path.open("rb") as metadata:
                                raw = metadata.read(8192)
                            metadata_preview[entry.relative_path] = raw.decode(
                                "utf-8-sig", errors="replace"
                            )
                    if options is not None:
                        dataset = inspect_dataset(archive.entries, options, self.limits)
                    else:
                        dataset = inspect_yolo_dataset(
                            archive.entries, limits=self.limits
                        )
                        mask_pairs = inspect_mask_pairs(
                            archive.entries,
                            limits=self.limits,
                            other_dataset=dataset is not None,
                        )
                        dataset = mask_pairs if mask_pairs is not None else dataset
                    if dataset is not None:
                        detected_formats.append(
                            getattr(dataset, "configuration", "PNG-Maskenpaare")
                        )
                    if dataset is None:
                        candidates = tuple(
                            (entry.path, entry.relative_path, None)
                            for entry in archive.entries
                        )
                    else:
                        annotation_bytes += dataset.label_bytes
                        annotation_boxes += dataset.box_count
                        if (
                            annotation_bytes > self.limits.max_annotation_bytes
                            or annotation_boxes > self.limits.max_annotation_boxes
                        ):
                            raise ImportValidationError(
                                "Die Annotationen überschreiten das gemeinsame Importbudget."
                            )
                        indexed = {
                            entry.relative_path: entry.path for entry in archive.entries
                        }
                        candidates = tuple(
                            (indexed[item.relative_path], item.relative_path, item)
                            for item in dataset.images
                        )
                        issues.extend(
                            ImportIssue(issue.source_name, issue.message)
                            for issue in dataset.issues
                        )
                    files_seen += len(archive.entries)
                    payload_bytes += archive.total_bytes
                else:
                    inventory.append(name)
                    if options and options.mode not in {"auto", "images", "folders"}:
                        raise ImportValidationError(
                            "Dieses Verfahren benötigt ein ZIP- oder TAR-Archiv mit Bildern und Annotationen."
                        )
                    candidates = ((source, name, None),)
                    files_seen += 1
                    payload_bytes += size
                if files_seen > self.limits.max_files:
                    raise ImportValidationError("Zu viele Dateien im Import.")
                if payload_bytes + thumbnail_bytes > self.limits.max_total_bytes:
                    raise ImportValidationError(
                        "Der Import überschreitet das Gesamtgrößenlimit."
                    )
                for path, source_name, proposal in candidates:
                    try:
                        validated = validate_image(
                            path, source_name, limits=self.limits
                        )
                        hint = (
                            folder_label(source_name, options)
                            if options and options.mode == "folders"
                            else None
                        )
                        if (
                            proposal is not None
                            and proposal.annotation.label is ImageLabel.UNLABELED
                        ):
                            proposal = None
                        if (
                            proposal is not None
                            and proposal.annotation.label is ImageLabel.BAD
                            and not proposal.annotation.boxes
                        ):
                            hint = ImageLabel.BAD
                            proposal = None
                        folder_label_value = hint or (
                            _folder_label(source_name)
                            if suggest_folder_labels and proposal is None
                            else None
                        )
                        if proposal is not None and validated.orientation != 1:
                            raise ImportValidationError(
                                "Importierte Labels bei gedrehten oder gespiegelten EXIF-Bildern sind nicht eindeutig. "
                                "Bildausrichtung und Labels vor dem Import vereinheitlichen."
                            )
                    except ImportValidationError as exc:
                        issues.append(ImportIssue(source_name, str(exc)))
                        continue
                    thumbnail_bytes += len(validated.thumbnail)
                    if payload_bytes + thumbnail_bytes > self.limits.max_total_bytes:
                        raise ImportValidationError(
                            "Der Import einschließlich Vorschauen ist zu groß."
                        )
                    previous = existing.get(validated.sha256)
                    staged = staged_by_sha.get(validated.sha256)
                    incoming = _StagedImage(
                        path=path,
                        image=validated,
                        metadata=ImageMetadata(
                            sha256=validated.sha256,
                            original_name=validated.normalized_name,
                            media_type=validated.media_type,
                            width=validated.width,
                            height=validated.height,
                            source_split=proposal.source_split
                            if proposal is not None
                            else previous.source_split
                            if previous
                            else None,
                        ),
                        proposal=proposal.annotation if proposal is not None else None,
                        folder_label=folder_label_value if previous is None else None,
                    )
                    staged_by_sha[validated.sha256] = _merge_staged(
                        previous, staged, incoming
                    )
                    items.append(
                        PreviewImage(
                            source_name=source_name,
                            image=validated,
                            duplicate=previous is not None or staged is not None,
                            label=ImageLabel.UNLABELED,
                            warnings=proposal.warnings
                            if proposal is not None
                            else (
                                (
                                    "Ordnerhinweis ignoriert: Die vorhandene Annotation bleibt erhalten.",
                                )
                                if folder_label_value is not None
                                and previous is not None
                                else ()
                            ),
                        )
                    )
            if upload_count == 0:
                raise ImportValidationError("Keine Dateien ausgewählt.")
            # Reconcile all preview rows after merging generic and annotated dataset uploads,
            # independent of input order. Every duplicate shows its final proposal.
            for position, item in enumerate(items):
                staged = staged_by_sha[item.image.sha256]
                previous = existing.get(item.image.sha256)
                annotation = staged.proposal or (
                    previous.annotation
                    if previous
                    else Annotation(staged.folder_label or ImageLabel.UNLABELED)
                )
                items[position] = replace(
                    item,
                    label=annotation.label,
                    boxes=annotation.boxes,
                    source_split=staged.metadata.source_split,
                    proposed=staged.proposal is not None
                    or staged.folder_label is not None,
                    folder_suggestion=staged.folder_label is not None
                    and staged.proposal is None,
                    warnings=item.warnings
                    + (
                        (
                            "Ordnername: unbestätigter Entwurf; Bild und gegebenenfalls Fehlerboxen prüfen.",
                        )
                        if staged.folder_label is not None and staged.proposal is None
                        else ()
                    ),
                )
            prepared = PreparedImport(
                self.repository,
                project_id,
                actor.subject,
                temporary,
                self.limits,
                tuple(items),
                tuple(issues),
                tuple(staged_by_sha.values()),
                files_seen,
            )
            prepared.inventory = tuple(inventory)
            prepared.metadata_preview = metadata_preview
            prepared.detected_formats = tuple(detected_formats)
            prepared.import_mode = options.mode if options else "legacy"
            return prepared
        except (OSError, sqlite3.Error):
            if temporary is not None:
                temporary.cleanup()
            raise ImportValidationError(
                "Die Importvorschau konnte nicht sicher erstellt werden."
            ) from None
        except BaseException:
            if temporary is not None:
                temporary.cleanup()
            raise

    def _spool(
        self,
        upload: Upload,
        destination: Path,
        previously_read: int,
        *,
        storage_remaining: int | None = None,
    ) -> tuple[int, bool]:
        remaining = self.limits.max_upload_bytes - previously_read
        next_space_check = 0
        if storage_remaining is None:
            storage_remaining = (
                StorageBudget(self.repository.database.path.parent).report().free
            )
        if remaining <= 0:
            raise ImportValidationError(
                "Die Uploads überschreiten das Gesamtgrößenlimit."
            )

        def read(length: int) -> bytes:
            block = upload.stream.read(length)
            if not isinstance(block, bytes):
                raise ImportValidationError("Der Upload muss Binärdaten liefern.")
            return block

        # BinaryIO.read(n) is allowed to return fewer than n bytes. Accumulate
        # the signature before deciding which upload budget and decoder to use.
        header = bytearray()
        while len(header) < 512:
            block = read(min(512 - len(header), remaining - len(header) + 1))
            if not block:
                break
            header.extend(block)
            if len(header) > remaining:
                raise ImportValidationError(
                    "Die Uploads überschreiten ein Größenlimit."
                )
        signature = bytes(header)
        is_archive = archive_kind(signature, upload.name) is not None
        if not is_archive:
            remaining = min(remaining, self.limits.max_file_bytes)
        size = len(signature)
        if size > storage_remaining:
            raise ImportValidationError(
                "Zu wenig Datenspeicher für die Importkopie einschließlich Reserve."
            )
        if size > remaining:
            raise ImportValidationError("Die Uploads überschreiten ein Größenlimit.")
        with destination.open("xb") as output:
            output.write(signature)
            while block := read(min(64 * 1024, remaining - size + 1)):
                size += len(block)
                if size > storage_remaining:
                    raise ImportValidationError(
                        "Zu wenig Datenspeicher für die Importkopie einschließlich Reserve."
                    )
                if size > remaining:
                    raise ImportValidationError(
                        "Die Uploads überschreiten ein Größenlimit."
                    )
                if size >= next_space_check:
                    if shutil.disk_usage(destination.parent).free < 256 * 1024**2:
                        raise ImportValidationError(
                            "Zu wenig freier Speicher für den Import (256 MiB Reserve erforderlich)."
                        )
                    next_space_check = size + 16 * 1024**2
                output.write(block)
        return size, is_archive
