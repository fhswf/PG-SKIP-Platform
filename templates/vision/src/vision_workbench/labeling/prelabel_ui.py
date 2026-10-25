"""Optional single-image suggestions in the existing labeling workspace."""

import streamlit as st

from vision_workbench.core.access import Principal
from vision_workbench.core.domain import ImageLabel, ModelStatus
from vision_workbench.labeling.prelabel_service import PrelabelService
from vision_workbench.storage.repository import (
    AnnotationConflictError,
    ImageRecord,
    Repository,
)
from vision_workbench.training.service import TrainingService


def prelabel_controls(
    repository: Repository, actor: Principal, image: ImageRecord
) -> None:
    """Offer released-model suggestions for the selected unlabelled image only."""
    with st.expander("Mit Modell vorbeschriften"):
        st.caption(
            "Ein freigegebenes Modell schlägt ein Label und Fehlerbereiche vor. "
            "Prüfe den gespeicherten Entwurf und bestätige ihn vor dem Training."
        )
        if (
            image.annotation.label is not ImageLabel.UNLABELED
            or image.annotation.confirmed
        ):
            st.info("Wähle für die Vorbeschriftung ein noch unbeschriftetes Bild.")
            return
        models = [
            model
            for model in TrainingService(repository).list_models(actor=actor)
            if model.status is ModelStatus.RELEASED
        ]
        if not models:
            st.info("Gib zuerst eine geprüfte Modellversion frei.")
            return
        model_id = st.selectbox(
            "Freigegebenes Modell",
            [model.id for model in models],
            format_func=lambda identifier: identifier[:12],
            key="prelabel_model",
        )
        threshold = st.slider(
            "Vorschlags-Threshold", 0.01, 0.99, 0.25, 0.01, key="prelabel_threshold"
        )
        if st.button("Vorschlag für dieses Bild erstellen", key=f"prelabel_{image.id}"):
            try:
                with st.spinner("Modell erstellt einen Vorschlag …"):
                    saved = PrelabelService(repository).suggest(
                        image.id,
                        model_id,
                        threshold,
                        expected_revision=image.revision,
                        actor=actor,
                    )
            except AnnotationConflictError:
                st.session_state["label_error"] = (
                    "Das Bild wurde gleichzeitig bearbeitet. Bitte den aktuellen Stand prüfen."
                )
                st.rerun()
            except (ValueError, PermissionError, OSError):
                st.error(
                    "Der Vorschlag konnte nicht erstellt werden. Bitte Bild, Modellfreigabe und Verfügbarkeit prüfen."
                )
            else:
                st.session_state["label_notice"] = (
                    f"Modellvorschlag gespeichert: {saved.annotation.label.display_name}, "
                    f"{len(saved.annotation.boxes)} Fehlerbereiche · noch nicht bestätigt · "
                    f"Modell {model_id[:12]} · Threshold {threshold:.2f}"
                )
                st.rerun()
