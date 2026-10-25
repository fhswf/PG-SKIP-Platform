"""Role-filtered model use with transient results and immediate downloads."""

import streamlit as st

from vision_workbench.core.access import Principal, Role
from vision_workbench.datasets.import_service import Upload
from vision_workbench.inference.components.live_camera import (
    camera_controls,
)
from vision_workbench.inference.service import InferenceService
from vision_workbench.ml.device import DeviceUnavailableError
from vision_workbench.storage.repository import Repository
from vision_workbench.training.service import TrainingService
from vision_workbench.ui.state import clear_results


def inference_page(repository: Repository, actor: Principal) -> None:
    """Use the existing role-filtered model selector for uploads and continuous camera."""
    st.header("Modell nutzen")
    service = TrainingService(repository)
    models = service.list_models(actor=actor)
    if not models:
        clear_results()
        st.info("Für dein Konto ist noch keine Modellversion verfügbar.")
        return
    indexed = {model.id: model for model in models}
    selected = st.selectbox(
        "Modell",
        list(indexed),
        format_func=lambda identifier: (
            f"{identifier[:12]} · {indexed[identifier].status.display_name}"
        ),
        on_change=clear_results,
    )
    approved_threshold = service.operating_threshold(selected, actor=actor)
    test_mode = actor.role is Role.DEVELOPER and st.checkbox(
        "Entwicklertest: Threshold abweichend ausprobieren",
        key=f"inference_test_mode_{selected}",
        on_change=clear_results,
    )
    threshold = approved_threshold
    if test_mode:
        st.warning(
            "Testmodus: Diese Ergebnisse verwenden keine freigegebenen Betriebsparameter."
        )
        threshold = st.slider(
            "Defekt-Threshold im Testmodus",
            min_value=0.0,
            max_value=1.0,
            value=float(approved_threshold),
            step=0.01,
            key=f"inference_test_threshold_{selected}",
            on_change=clear_results,
        )
    else:
        st.caption(
            f"Verbindlicher Defekt-Threshold dieser Modellversion: {approved_threshold:g}"
        )
    st.caption(
        "Mindestens ein Fehlerbereich mit Score oberhalb des Thresholds bedeutet Ausschuss. Der Defektscore ist der höchste beobachtete Box-Score, keine Wahrscheinlichkeit für ein fehlerfreies Bild."
    )
    mode = st.radio(
        "Eingabe",
        ["Bilder hochladen", "Live-Kamera"],
        horizontal=True,
        on_change=clear_results,
    )
    if mode == "Live-Kamera":
        camera_controls(repository, actor, selected, threshold)
        return
    nonce = st.session_state.get("inference_upload_nonce", 0)
    uploads = st.file_uploader(
        "Bilder zur Prüfung",
        type=["jpg", "jpeg", "png"],
        accept_multiple_files=True,
        max_upload_size=25,
        key=f"inference_uploads_{nonce}",
        on_change=clear_results,
    )
    st.caption(
        "Maximal 32 Bilder, 25 MiB je Datei und 128 MiB insgesamt. Bilder werden nur vorübergehend verarbeitet. Ergebnis-PNGs haben maximal 2048 Pixel Kantenlänge."
    )
    if st.button("Bilder prüfen", type="primary", disabled=not uploads):
        clear_results()
        try:
            for upload in uploads:
                upload.seek(0)
            with st.spinner("Modell prüft die Bilder …"):
                batch = InferenceService(repository).run(
                    selected,
                    [Upload(upload.name, upload) for upload in uploads],
                    threshold,
                    actor=actor,
                )
        except DeviceUnavailableError as exc:
            st.error(str(exc))
        except (ValueError, OSError, PermissionError):
            st.error(
                "Die Bildprüfung konnte nicht abgeschlossen werden. Bitte gültige JPEG/PNG-Dateien, Größenlimits und Modellfreigabe prüfen."
            )
        else:
            st.session_state["inference_result"] = batch
    batch = st.session_state.get("inference_result")
    if batch is None:
        return
    try:
        service.get_model(batch.model_id, actor=actor)
    except PermissionError:
        clear_results()
        st.warning(
            "Diese Modellversion ist nicht mehr verfügbar. Bitte ein anderes Modell auswählen."
        )
        return
    st.subheader("Prüfergebnisse")
    st.caption(
        f"Modell {batch.model_id[:12]} · Threshold {batch.threshold:.2f} · Scores unter 0,001 werden vom Detektor nicht ausgegeben."
    )
    st.dataframe(
        [
            {
                "Datei": item.name,
                "Ergebnis": item.prediction.label.display_name,
                "Max. beobachteter Defektscore": item.prediction.defect_score,
                "Fehlerbereiche": len(item.prediction.detections),
            }
            for item in batch.images
        ],
        hide_index=True,
        width="stretch",
    )
    left, right = st.columns(2)
    left.download_button(
        "CSV herunterladen", batch.csv, file_name="vision-results.csv", mime="text/csv"
    )
    right.download_button(
        "ZIP mit Ergebnisbildern herunterladen",
        batch.archive,
        file_name="vision-results.zip",
        mime="application/zip",
    )
    for item in batch.images:
        with st.expander(
            f"{item.name} · {item.prediction.label.display_name}",
            expanded=len(batch.images) == 1,
        ):
            st.image(item.annotated, caption=item.name, width="stretch")
            st.write(f"Beobachteter Defektscore: {item.prediction.defect_score:.3f}")
            if item.prediction.detections:
                st.dataframe(
                    [
                        {
                            "Fehlerbereich": index + 1,
                            "Score": detection.score,
                            "x_min": detection.box.x_min,
                            "y_min": detection.box.y_min,
                            "x_max": detection.box.x_max,
                            "y_max": detection.box.y_max,
                        }
                        for index, detection in enumerate(item.prediction.detections)
                    ],
                    hide_index=True,
                )
    if st.button("Bilder und Ergebnisse verwerfen"):
        clear_results()
        st.session_state["inference_upload_nonce"] = nonce + 1
        st.rerun()
