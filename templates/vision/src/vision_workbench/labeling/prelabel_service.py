"""Revision-safe draft suggestions using an explicitly released model."""

from hashlib import sha256
from io import BytesIO

from vision_workbench.core.access import Principal, require_developer
from vision_workbench.core.domain import Annotation, ImageLabel, ModelStatus
from vision_workbench.datasets.import_service import Upload
from vision_workbench.datasets.limits import ImportLimits
from vision_workbench.inference.service import InferenceService
from vision_workbench.storage.paths import confined_path
from vision_workbench.storage.repository import (
    AnnotationConflictError,
    ImageRecord,
    Repository,
)
from vision_workbench.training.service import TrainingService


class PrelabelService:
    """Per-UI-request adapter from released-model inference to an unconfirmed annotation."""

    def __init__(self, repository: Repository):
        self.repository = repository

    def suggest(
        self,
        image_id: str,
        model_id: str,
        threshold: float,
        *,
        expected_revision: int,
        actor: Principal,
    ) -> ImageRecord:
        """Authorize developer/released model, verify bytes, infer and CAS-save a draft."""
        require_developer(actor)
        image = self.repository.get_image(image_id, actor=actor)
        if image.revision != expected_revision:
            raise AnnotationConflictError("Das Bild wurde inzwischen bearbeitet.")
        if (
            image.annotation.confirmed
            or image.annotation.label is not ImageLabel.UNLABELED
        ):
            raise ValueError("Vorbeschriftung benötigt ein noch unbeschriftetes Bild.")
        models = TrainingService(self.repository)
        if models.get_model(model_id, actor=actor).status is not ModelStatus.RELEASED:
            raise PermissionError(
                "Für Vorschläge ist ein freigegebenes Modell erforderlich."
            )
        path = confined_path(self.repository.database.path.parent, image.relative_path)
        with path.open("rb") as source:
            raw = source.read(ImportLimits().max_file_bytes + 1)
        if (
            len(raw) > ImportLimits().max_file_bytes
            or sha256(raw).hexdigest() != image.sha256
        ):
            raise ValueError(
                "Das Originalbild stimmt nicht mit seiner Prüfsumme überein."
            )
        result = InferenceService(self.repository).run(
            model_id,
            [Upload(image.original_name, BytesIO(raw))],
            threshold,
            actor=actor,
        )
        if models.get_model(model_id, actor=actor).status is not ModelStatus.RELEASED:
            raise PermissionError("Das Modell ist nicht mehr freigegeben.")
        prediction = result.images[0].prediction
        # The same CAS used by manual editing rejects edits made during inference.
        return self.repository.save_annotation(
            image_id,
            Annotation(
                prediction.label,
                tuple(item.box for item in prediction.detections),
                False,
            ),
            expected_revision=expected_revision,
            actor=actor,
        )
