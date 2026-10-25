"""Label a paused camera photo in memory and save only on explicit approval."""

import streamlit as st

from vision_workbench.auth.ui import recheck_actor
from vision_workbench.core.access import Principal, require_developer
from vision_workbench.core.domain import Annotation, ImageLabel
from vision_workbench.datasets.capture import parse_boxes, save_photo
from vision_workbench.labeling.components.box_editor import photo_box_editor
from vision_workbench.storage.repository import Repository


def discard_photo() -> None:
    photo = st.session_state.pop("camera_photo", None)
    if photo is not None:
        st.session_state["live_resume"] = photo.id
    st.session_state.pop("camera_boxes", None)
    st.session_state.pop("camera_revision", None)


def photo_review(repository: Repository, actor: Principal, project_id: str) -> None:
    """Confirm good without boxes or bad with manually drawn defect boxes."""
    require_developer(actor)
    for key, show in (("camera_notice", st.success), ("camera_error", st.error)):
        message = st.session_state.get(key)
        if message:
            show(message)
    photo = st.session_state.get("camera_photo")
    if photo is None:
        return
    if photo.owner != actor.subject:
        discard_photo()
        return
    st.subheader("Pausiertes Foto labeln")
    st.caption(
        f"{photo.width} × {photo.height} Pixel · Noch nicht im Datensatz gespeichert."
    )
    label = st.radio(
        "Foto klassifizieren",
        [ImageLabel.GOOD, ImageLabel.BAD],
        format_func=lambda value: (
            "Gut / Fehlerfrei" if value is ImageLabel.GOOD else "Bad / Ausschuss"
        ),
        horizontal=True,
        key=f"photo_label_{photo.id}",
    )
    boxes = st.session_state.get("camera_boxes", ()) if label is ImageLabel.BAD else ()
    if label is ImageLabel.BAD:
        st.caption(
            "Eine oder mehrere Boxen um die tatsächlichen Fehler ziehen; Boxen können verschoben und gelöscht werden."
        )
        revision = st.session_state.get("camera_revision", 0)

        def changed() -> None:
            current = recheck_actor(actor)
            require_developer(current)
            if st.session_state.get("camera_photo") != photo:
                return
            event = st.session_state.get(f"photo_editor_{photo.id}", {}).get("changed")
            try:
                st.session_state["camera_boxes"] = parse_boxes(
                    event, photo, st.session_state.get("camera_revision", 0)
                )
            except ValueError as exc:
                st.session_state["camera_error"] = str(exc)
            else:
                st.session_state.pop("camera_error", None)
                st.session_state["camera_revision"] = (
                    st.session_state.get("camera_revision", 0) + 1
                )

        photo_box_editor(photo, boxes, revision, changed)
    else:
        st.image(photo.raw, width="stretch")
    approved = st.checkbox(
        "Ich habe das Foto, die Klassifizierung und die Fehlerboxen geprüft.",
        key=f"photo_confirm_{photo.id}_{label}_{st.session_state.get('camera_revision', 0)}",
    )
    left, right = st.columns(2)
    if left.button(
        "Bild bestätigen und hinzufügen",
        type="primary",
        disabled=not approved or (label is ImageLabel.BAD and not boxes),
    ):
        try:
            result = save_photo(
                repository,
                project_id,
                photo,
                Annotation(label, boxes, True),
                actor=recheck_actor(actor),
            )
        except (ValueError, OSError) as exc:
            st.error(
                str(exc)
                if isinstance(exc, ValueError)
                else "Die Aufnahme konnte nicht gespeichert werden."
            )
        else:
            st.session_state["camera_notice"] = (
                "Foto mit bestätigtem Label zum Projekt hinzugefügt."
                if result.added
                else "Foto bereits vorhanden; bestehende Labels bleiben unverändert."
            )
            discard_photo()
            st.rerun(scope="fragment")
    if right.button("Aufnahme verwerfen"):
        discard_photo()
        st.rerun(scope="fragment")
    st.caption(
        "Neue Kameraaufnahmen werden als Trainingsbilder ergänzt. Für ein aktualisiertes Modell eine neue Datensatz-Version erstellen und trainieren."
    )
