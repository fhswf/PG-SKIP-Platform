"""Small native Streamlit v2 editor; no unmaintained canvas dependency."""

from base64 import b64encode
from dataclasses import asdict
from importlib.resources import files

import streamlit as st

from vision_workbench.auth.ui import recheck_actor
from vision_workbench.core.access import Principal, require_developer
from vision_workbench.core.domain import Annotation, Box, ImageLabel
from vision_workbench.storage.repository import (
    AnnotationConflictError,
    ImageRecord,
    Repository,
)

MAX_BOXES = 1000

_COMPONENT = st.components.v2.component(
    "vision_box_editor",
    html="""<div class="tools"><button data-tool="draw">Box zeichnen</button><button data-tool="select">Auswählen / Verschieben</button><button data-tool="delete">Box löschen</button></div>
    <canvas tabindex="0" aria-label="Bild mit bearbeitbaren Fehlerbereichen"></canvas><p role="status" aria-live="polite"></p>""",
    css="""canvas {display:block;width:100%;max-width:100%;height:auto;touch-action:none;background:white;outline:1px solid #8390a3;border-radius:6px;cursor:crosshair}
    .tools {display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px}
    button {border:1px solid #8390a3;border-radius:6px;padding:8px;color:var(--st-text-color);background:var(--st-background-color);cursor:pointer}
    button[aria-pressed=true] {border-color:#eb8c27;background:#eb8c2722} button:disabled{opacity:.45;cursor:default}
    p {font-size:13px;color:var(--st-text-color)}""",
    js=files("vision_workbench.labeling.components")
    .joinpath("box_editor.js")
    .read_text(encoding="utf-8"),
)


def save_editor_event(
    repository: Repository, actor: Principal, image_id: str, event: object
) -> ImageRecord:
    """Validate a browser box edit and persist an unconfirmed revision with CAS."""
    require_developer(actor)
    if (
        not isinstance(event, dict)
        or set(event) != {"image_id", "revision", "boxes"}
        or event["image_id"] != image_id
    ):
        raise ValueError("Ungültige Editoränderung.")
    boxes = event["boxes"]
    if not isinstance(boxes, list) or len(boxes) > MAX_BOXES:
        raise ValueError("Zu viele Fehlerbereiche.")
    try:
        parsed = tuple(Box(**box) for box in boxes)
    except (TypeError, ValueError):
        raise ValueError("Ungültige Boxkoordinaten.") from None
    image = repository.get_image(image_id, actor=actor)
    if image.annotation.label is not ImageLabel.BAD:
        raise ValueError("Fehlerbereiche sind nur bei Ausschuss erlaubt.")
    # Every geometry edit is saved as a draft until explicitly confirmed.
    return repository.save_annotation(
        image_id,
        Annotation(ImageLabel.BAD, parsed, False),
        expected_revision=event["revision"],
        actor=actor,
    )


def box_editor(
    repository: Repository, actor: Principal, image: ImageRecord, preview: bytes
) -> None:
    """Mount the editor for one selected image; autosave uses its captured revision."""
    key = f"box_editor_{image.id}"

    def changed() -> None:
        event = st.session_state.get(key, {}).get("changed")
        if event is None:
            return
        try:
            saved = save_editor_event(repository, recheck_actor(actor), image.id, event)
        except AnnotationConflictError:
            st.session_state["label_error"] = (
                "Das Bild wurde gleichzeitig bearbeitet. Der aktuelle Stand wurde geladen; bitte deine Änderung erneut prüfen."
            )
        except (ValueError, KeyError):
            st.session_state["label_error"] = (
                "Die Editoränderung konnte nicht gespeichert werden. Bitte das Bild erneut öffnen."
            )
        else:
            st.session_state["label_notice"] = (
                f"Automatisch gespeichert · Revision {saved.revision} · noch nicht bestätigt"
            )

    _COMPONENT(
        data={
            "image_id": image.id,
            "revision": image.revision,
            "image": "data:image/png;base64," + b64encode(preview).decode("ascii"),
            "boxes": [asdict(box) for box in image.annotation.boxes],
            "max_boxes": MAX_BOXES,
            "original_width": image.width,
            "original_height": image.height,
        },
        key=key,
        on_changed_change=changed,
    )


def photo_box_editor(photo, boxes: tuple[Box, ...], revision: int, changed) -> None:
    """Edit a transient camera draft with the existing normalized-box canvas."""
    _COMPONENT(
        data={
            "image_id": photo.id,
            "revision": revision,
            "image": "data:image/jpeg;base64," + b64encode(photo.raw).decode("ascii"),
            "boxes": [asdict(box) for box in boxes],
            "max_boxes": MAX_BOXES,
            "original_width": photo.width,
            "original_height": photo.height,
        },
        key=f"photo_editor_{photo.id}",
        on_changed_change=changed,
    )
