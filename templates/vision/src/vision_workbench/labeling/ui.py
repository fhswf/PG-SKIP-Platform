"""Three-column labeling workspace with thumbnails and revision-safe autosave."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path

import streamlit as st
from PIL import Image

from vision_workbench.auth.ui import recheck_actor
from vision_workbench.core.access import Principal
from vision_workbench.core.domain import Annotation, ImageLabel
from vision_workbench.datasets.limits import ImportLimits
from vision_workbench.labeling.components.box_editor import box_editor
from vision_workbench.labeling.prelabel_ui import prelabel_controls
from vision_workbench.storage.repository import (
    AnnotationConflictError,
    ImageRecord,
    Repository,
)


@st.cache_data(max_entries=128, show_spinner=False)
def _preview(path: str, digest: str, edge: int) -> bytes:
    """Verify stored image hashes and cache only metadata-free, bounded UI previews."""
    limits = ImportLimits()
    with Path(path).open("rb") as source:
        raw = source.read(limits.max_file_bytes + 1)
    if len(raw) > limits.max_file_bytes or sha256(raw).hexdigest() != digest:
        raise ValueError(
            "Das gespeicherte Bild stimmt nicht mit seiner Prüfsumme überein."
        )
    with Image.open(BytesIO(raw), formats=("JPEG", "PNG")) as original:
        if original.width * original.height > limits.max_pixels:
            raise ValueError("Das Bild überschreitet die erlaubte Pixelzahl.")
        with original.convert("RGBA") as converted:
            converted.thumbnail((edge, edge), Image.Resampling.LANCZOS)
            with (
                Image.new("RGB", converted.size, "white") as clean,
                BytesIO() as output,
            ):
                clean.paste(converted, mask=converted.getchannel("A"))
                clean.save(output, format="PNG")
                return output.getvalue()


def _select(key: str, image_id: str) -> None:
    st.session_state[key] = image_id


def _save(
    repository: Repository, actor: Principal, image: ImageRecord, annotation: Annotation
) -> None:
    """Persist a manual label change with CAS and show conflicts without overwriting edits."""
    actor = recheck_actor(actor)
    try:
        saved = repository.save_annotation(
            image.id, annotation, expected_revision=image.revision, actor=actor
        )
    except AnnotationConflictError:
        st.session_state["label_error"] = (
            "Das Bild wurde gleichzeitig bearbeitet. Bitte den neu geladenen Stand prüfen."
        )
    except ValueError:
        st.session_state["label_error"] = (
            "Die Annotation ist unvollständig oder ungültig."
        )
    else:
        suffix = "bestätigt" if saved.annotation.confirmed else "noch nicht bestätigt"
        st.session_state["label_notice"] = (
            f"Automatisch gespeichert · Revision {saved.revision} · {suffix}"
        )


def labeling(repository: Repository, project_id: str, actor: Principal) -> None:
    """Render revision-safe dataset editing and optional released-model prelabeling."""
    st.subheader("Bilder labeln")
    for state_key, show in (("label_error", st.error), ("label_notice", st.success)):
        message = st.session_state.pop(state_key, None)
        if message:
            show(message)
    records = repository.list_images(project_id, actor=actor)
    if not records:
        st.info("Importiere zuerst Bilder in dieses Projekt.")
        return
    confirmed = sum(record.annotation.confirmed for record in records)
    st.progress(
        confirmed / len(records),
        text=f"{confirmed} von {len(records)} Bildern bestätigt",
    )
    filters = {
        "Alle": lambda record: True,
        "Unbearbeitet": lambda record: not record.annotation.confirmed,
        "Fehlerfrei": lambda record: record.annotation.label is ImageLabel.GOOD,
        "Ausschuss": lambda record: record.annotation.label is ImageLabel.BAD,
    }
    left, center, right = st.columns([1, 3, 1.15])
    selected_key = f"label_selected_{project_id}"
    with left:
        selected_filter = st.selectbox(
            "Bildfilter", list(filters), key=f"label_filter_{project_id}"
        )
        filtered = [record for record in records if filters[selected_filter](record)]
        if not filtered:
            st.info("Keine Bilder für diesen Filter.")
            return
        ids = [record.id for record in filtered]
        if st.session_state.get(selected_key) not in ids:
            st.session_state[selected_key] = ids[0]
        position = ids.index(st.session_state[selected_key])
        image = filtered[position]
        page = position // 6
        st.caption(
            f"Bilder {page * 6 + 1}–{min(len(filtered), (page + 1) * 6)} von {len(filtered)}"
        )
        for record in filtered[page * 6 : (page + 1) * 6]:
            try:
                thumbnail = _preview(
                    str(repository.database.path.parent / record.relative_path),
                    record.sha256,
                    160,
                )
            except (ValueError, OSError):
                st.caption("Vorschau nicht verfügbar")
            else:
                st.image(thumbnail, width=120)
            st.button(
                record.original_name,
                key=f"thumb_{record.id}",
                type="primary" if record.id == image.id else "secondary",
                on_click=_select,
                args=(selected_key, record.id),
                width="stretch",
            )
            st.caption(
                record.annotation.label.display_name
                + (" · bestätigt" if record.annotation.confirmed else " · Entwurf")
            )
        previous, following = st.columns(2)
        previous.button(
            "◀ Liste",
            disabled=page == 0,
            on_click=_select,
            args=(selected_key, ids[max(0, (page - 1) * 6)]),
        )
        following.button(
            "Liste ▶",
            disabled=(page + 1) * 6 >= len(ids),
            on_click=_select,
            args=(selected_key, ids[min(len(ids) - 1, (page + 1) * 6)]),
        )
    with center:
        st.text(image.original_name)
        st.caption(
            f"{image.width} × {image.height} Pixel · Bild {position + 1}/{len(filtered)}"
        )
        try:
            preview = _preview(
                str(repository.database.path.parent / image.relative_path),
                image.sha256,
                1000,
            )
        except (ValueError, OSError):
            st.error("Das Originalbild kann nicht geprüft und angezeigt werden.")
        else:
            if image.annotation.label is ImageLabel.BAD:
                box_editor(repository, actor, image, preview)
            else:
                st.image(preview, width="stretch")
        previous, following = st.columns(2)
        previous.button(
            "Vorheriges Bild",
            disabled=position == 0,
            on_click=_select,
            args=(selected_key, ids[max(0, position - 1)]),
        )
        following.button(
            "Nächstes Bild",
            disabled=position == len(ids) - 1,
            on_click=_select,
            args=(selected_key, ids[min(len(ids) - 1, position + 1)]),
        )
    with right:
        st.markdown("**Bildstatus**")
        st.write(image.annotation.label.display_name)
        st.caption(
            f"{len(image.annotation.boxes)} Fehlerbereiche · Revision {image.revision}"
        )
        st.caption(
            "Bestätigt" if image.annotation.confirmed else "Noch nicht bestätigt"
        )
        st.button(
            "Als Fehlerfrei markieren",
            on_click=_save,
            args=(repository, actor, image, Annotation(ImageLabel.GOOD, (), True)),
            width="stretch",
        )
        st.caption("Fehlerfrei entfernt alle Fehlerbereiche und bestätigt das Bild.")
        st.button(
            "Als Ausschuss markieren",
            disabled=image.annotation.label is ImageLabel.BAD,
            on_click=_save,
            args=(
                repository,
                actor,
                image,
                Annotation(ImageLabel.BAD, image.annotation.boxes, False),
            ),
            width="stretch",
        )
        if image.annotation.label is ImageLabel.BAD:
            valid = bool(image.annotation.boxes)
            if valid:
                st.button(
                    "Annotation bestätigen",
                    disabled=image.annotation.confirmed,
                    on_click=_save,
                    args=(
                        repository,
                        actor,
                        image,
                        Annotation(ImageLabel.BAD, image.annotation.boxes, True),
                    ),
                    width="stretch",
                )
            else:
                st.info(
                    "Zeichne mindestens einen Fehlerbereich, bevor du das Bild bestätigst."
                )
            st.caption(
                "Boxen werden nach jeder Änderung automatisch gespeichert. Geänderte Boxen bleiben bis zur Bestätigung ein Entwurf."
            )
        if image.annotation.confirmed:
            st.button(
                "Bestätigung zurücknehmen",
                on_click=_save,
                args=(
                    repository,
                    actor,
                    image,
                    Annotation(image.annotation.label, image.annotation.boxes, False),
                ),
                width="stretch",
            )

        prelabel_controls(repository, actor, image)
