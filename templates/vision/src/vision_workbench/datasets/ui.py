"""Authenticate once per rerun and route role-visible Vision workspaces.

Dataset preparation and labeling call repository-backed services; training runs
in a separate worker. Model use exposes uploads and the transient browser stream.
"""

from __future__ import annotations

import streamlit as st

from vision_workbench.core.access import Principal
from vision_workbench.core.errors import ImportValidationError
from vision_workbench.datasets.catalog_ui import catalog_search, huggingface_details
from vision_workbench.datasets.formats.mvtec_screw import SCREW_SOURCE
from vision_workbench.datasets.formats.options import ImportOptions
from vision_workbench.datasets.import_options_ui import import_options
from vision_workbench.datasets.import_service import ImportService, Upload
from vision_workbench.datasets.sources.catalog import provider_from_url
from vision_workbench.infrastructure.storage_budget import StorageBudget, browser_limits
from vision_workbench.storage.repository import DuplicateConflictError, Repository
from vision_workbench.ui.state import clear_preview


def _preview(actor: Principal) -> None:
    prepared = st.session_state.get("import_preview")
    if prepared is None:
        return
    st.subheader("Import prüfen")
    if prepared.source_reference:
        st.caption(f"Dataset-Quelle: {prepared.source_reference}")
    if prepared.inventory:
        with st.expander(
            "Dateistruktur und mögliche Annotationsdateien",
            expanded=st.session_state.get("import_structure_only", False),
        ):
            st.code("\n".join(prepared.inventory[:2000]), language=None)
            if len(prepared.inventory) > 2000:
                st.caption(
                    f"{len(prepared.inventory)} Dateien insgesamt; Anzeige auf 2000 begrenzt."
                )
        st.caption(f"Importverfahren: {prepared.import_mode}")
        for name, content in prepared.metadata_preview.items():
            with st.expander(f"Annotationsdatei: {name} (erste 8 KiB)"):
                st.code(content, language=None)
        if prepared.detected_formats:
            st.caption(
                "Ausgewertete Struktur / Konfiguration: "
                + ", ".join(prepared.detected_formats)
            )
    if st.session_state.get("import_structure_only", False):
        st.info(
            "Dies ist die Strukturanzeige. Wähle oben die Zuordnung und erstelle die Importvorschau; hier wird nichts übernommen."
        )
        return
    summary = prepared.summary
    columns = st.columns(4)
    for column, name, value in zip(
        columns,
        ("Neue Bilder", "Dubletten", "Fehlerfrei", "Ausschuss"),
        (summary.new_images, summary.duplicates, summary.good, summary.bad),
    ):
        column.metric(name, value)
    st.caption(
        f"{summary.files} Dateien · {summary.unlabeled} unbearbeitete Bilder · "
        f"{summary.rejected} abgewiesene Einträge"
    )
    rows = [
        {
            "Datei": item.source_name,
            "Status": item.label.display_name,
            "Boxen": len(item.boxes),
            "Split": item.source_split or "Noch nicht zugeteilt",
            "Dublette": item.duplicate,
            "Hinweise": " ".join(item.image.warnings + item.warnings),
        }
        for item in prepared.items
    ]
    if rows:
        st.dataframe(rows, hide_index=True, width="stretch")
        selected = st.selectbox(
            "Bildvorschau",
            range(len(prepared.items)),
            format_func=lambda position: prepared.items[position].source_name,
        )
        item = prepared.items[selected]
        st.image(item.image.thumbnail, caption=item.source_name, width=256)
        if item.boxes:
            st.caption("Defektboxen in normalisierten Bildkoordinaten")
            st.dataframe(
                [
                    {
                        "x_min": box.x_min,
                        "y_min": box.y_min,
                        "x_max": box.x_max,
                        "y_max": box.y_max,
                    }
                    for box in item.boxes
                ],
                hide_index=True,
            )
    if prepared.issues:
        with st.expander("Abgewiesene Dateien", expanded=True):
            st.dataframe(
                [
                    {"Datei": issue.source_name, "Grund": issue.message}
                    for issue in prepared.issues
                ],
                hide_index=True,
                width="stretch",
            )
    if any(item.folder_suggestion for item in prepared.items):
        st.info(
            "Labels aus Ordnernamen werden als unbestätigte Entwürfe übernommen. "
            "Prüfe die Bilder anschließend unter Labeln. "
            "Ausschuss benötigt mindestens eine eingezeichnete Fehlerbox."
        )
    confirmed = False
    if prepared.requires_annotation_confirmation:
        confirmed = st.checkbox(
            "Ich habe die vorgeschlagenen Labels, Boxen und Splits geprüft.",
            key="confirm_imported_labels",
        )
    left, right = st.columns(2)
    if left.button(
        "Bilder übernehmen",
        type="primary",
        disabled=not prepared.items
        or (prepared.requires_annotation_confirmation and not confirmed),
    ):
        try:
            result = prepared.commit(actor=actor, confirm_annotations=confirmed)
        except (ImportValidationError, DuplicateConflictError) as exc:
            st.session_state["import_error"] = str(exc)
        else:
            st.session_state["import_notice"] = (
                f"{result.added} neue Bilder übernommen, "
                f"{result.duplicates} Dubletten erkannt."
            )
        finally:
            clear_preview()
        st.rerun()
    if right.button("Vorschau verwerfen"):
        clear_preview()
        st.rerun()


def render_dataset(repository: Repository, actor: Principal) -> None:
    st.header("Datensatz")
    error = st.session_state.pop("import_error", None)
    if error:
        st.error(error)
    notice = st.session_state.pop("import_notice", None)
    if notice:
        st.success(notice)
    with st.expander("Projekt anlegen"):
        with st.form("new_project"):
            name = st.text_input("Projektname", max_chars=120)
            if st.form_submit_button("Projekt erstellen"):
                try:
                    project = repository.create_project(name, actor=actor)
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    clear_preview()
                    st.session_state["project"] = project.id
                    st.rerun()
    projects = repository.list_projects(actor=actor)
    if not projects:
        st.info("Lege ein Projekt an, um Bilder zu importieren.")
        return
    names = {project.id: project.name for project in projects}
    project_id = st.selectbox(
        "Projekt",
        list(names),
        format_func=names.get,
        key="project",
        on_change=clear_preview,
    )
    records = repository.list_images(project_id, actor=actor)
    st.caption(f"{len(records)} gespeicherte Bilder in diesem Projekt")
    source = st.radio(
        "Importquelle",
        [
            "Dateien",
            "Direkter Downloadlink",
            "Kaggle",
            "Hugging Face",
            "MVTec-Schrauben",
            "Kamera",
        ],
        horizontal=True,
        on_change=clear_preview,
    )
    if source == "Kamera":
        from vision_workbench.inference.components.live_camera import camera_controls

        camera_controls(repository, actor, capture_project=project_id)
        return
    file_mib, batch_mib = browser_limits()
    budget = StorageBudget(repository.database.path.parent)
    space = budget.report()
    st.caption(
        f"Datenspeicher: {space.capacity / 1024**3:g} GiB konfiguriert; "
        f"{space.free / 1024**3:.2f} GiB verfügbar nach Reserve. "
        f"Browser-Uploads: höchstens {file_mib} MiB je Datei, {batch_mib} MiB zusammen. "
        "Größere Archive über Kaggle, Hugging Face oder HTTPS laden. "
        f"Remote-Archiv derzeit höchstens {min(8, space.free / (3 * 1024**3)):.2f} GiB "
        "(absolute Grenze 8 GiB). Platz für Entpacken und Versionen wird zusätzlich geprüft."
    )
    uploads = []
    url = ""
    hf_selection = ""
    hf_revision = "main"
    if source == "Dateien":
        st.caption(
            "Dateien aus deinem Plattform-Home oder aus Freigaben zuerst in der "
            "Plattform-Dateiablage herunterladen und hier hochladen. Eine direkte "
            "Anbindung ist mit der aktuellen Plattform-Anmeldung nicht verfügbar."
        )
        uploads = st.file_uploader(
            "JPEG-, PNG-, ZIP- oder TAR-Dateien (auch TAR.GZ, TAR.BZ2, TAR.XZ)",
            type=[
                "jpg",
                "jpeg",
                "png",
                "zip",
                "tar",
                "gz",
                "tgz",
                "bz2",
                "tbz2",
                "tbz",
                "xz",
                "txz",
            ],
            accept_multiple_files=True,
            max_upload_size=file_mib,
        )
    elif source == "Kaggle":
        catalog_search(source)
        url = st.text_input(
            "Kaggle-Dataset-URL oder owner/dataset",
            placeholder="https://www.kaggle.com/datasets/owner/dataset",
            key="catalog_reference_Kaggle",
            on_change=clear_preview,
            max_chars=512,
        )
        st.caption(
            "Optional eine feste Version mit /versions/NUMMER angeben. "
            "Öffentliche Datensätze können ohne Token funktionieren. "
            "Für geschützte Datensätze richtet der Betreiber den Zugriff ein; "
            "hier keine Zugangsdaten eingeben. Maximal 8 GiB Download, 8 GiB entpackte Daten und 25 MiB je Bild."
        )
    elif source == "Hugging Face":
        catalog_search(source)
        url = st.text_input(
            "Hugging-Face-Dataset-URL oder anbieter/dataset",
            placeholder="https://huggingface.co/datasets/anbieter/dataset",
            key="catalog_reference_Hugging Face",
            max_chars=512,
            on_change=clear_preview,
        )
    elif source == "MVTec-Schrauben":
        url = "mvtec-screw"
        st.caption(
            f"[MVTec AD – Schrauben]({SCREW_SOURCE}) · 480 Bilder: 361 Gut, 119 Ausschuss. "
            "CC BY-NC-SA 4.0, nur nichtkommerzielle Nutzung. "
            "Der Beispielsatz wird erst mit der Vorschau geladen. "
            "Originale Defektmasken werden in eine umschließende Fehlerbox je Bild umgewandelt. "
            "Eigener überwachter 70/15/15-Split, Seed 42; kein Original-Benchmark."
        )
        uploads = st.file_uploader(
            "Bereits heruntergeladenes screw.tar.xz (optional)",
            type=["xz"],
            max_upload_size=file_mib,
            help="Ohne Upload wird die lokale Beispielkopie verwendet; fehlt diese, startet ein Download von MVTec.",
        )
        uploads = [uploads] if uploads else []
    else:
        url = st.text_input("Direkter Downloadlink", type="password")
        st.caption(
            "Öffentlich erreichbare JPEG-, PNG-, ZIP- oder TAR-Datei über HTTPS."
        )
    effective_source = source
    if source == "Direkter Downloadlink" and url:
        try:
            effective_source = provider_from_url(url) or source
        except ImportValidationError as exc:
            st.error(str(exc))
            return
        if effective_source != source:
            st.info(f"Dataset-Seite erkannt: Import über {effective_source}.")
    if effective_source == "Hugging Face":
        if "catalog_pending_selection" in st.session_state:
            st.session_state["catalog_hf_selection"] = st.session_state.pop(
                "catalog_pending_selection"
            )
        hf_selection = st.text_input(
            "Ordner oder ZIP-/TAR-Datei (optional)",
            key="catalog_hf_selection",
            placeholder="z. B. train oder dataset.zip",
            max_chars=1024,
            on_change=clear_preview,
        )
        hf_revision = st.text_input(
            "Revision",
            value="main",
            max_chars=96,
            on_change=clear_preview,
            help="Branch, Tag oder Commit. Die tatsächlich geladene Commit-Version erscheint in der Vorschau.",
        )
        st.caption(
            "Öffentliche, frei zugängliche Datasets ohne API-Key. JPEG/PNG, "
            "YOLO-Ordner oder eine einzelne ZIP-/TAR-Datei; maximal 8 GiB Download und 8 GiB entpackte Daten. "
            "Für YOLO den gesamten Dataset-Ordner inklusive YAML und Labels wählen. "
            "Parquet sowie private oder zugangsbeschränkte Datasets werden noch nicht unterstützt."
        )
        huggingface_details(url, hf_revision)
    if sum(upload.size for upload in uploads) > batch_mib * 1024**2:
        st.error(
            f"Die Browser-Uploads überschreiten zusammen {batch_mib} MiB. "
            "Dateien entfernen oder den Remote-Import verwenden."
        )
        return
    try:
        options = ImportOptions() if source == "MVTec-Schrauben" else import_options()
        if source == "MVTec-Schrauben":
            st.caption(
                "Diese Beispielquelle verwendet fest die originalen MVTec-Masken. Für eigene Vorlabeling-Regeln das Archiv über Dateien importieren."
            )
    except ImportValidationError as exc:
        st.error(str(exc))
        return
    structure = st.button("Struktur ansehen", disabled=not (uploads or url))
    preview = st.button("Vorschau erstellen", disabled=not (uploads or url))
    if structure or preview:
        clear_preview()
        service = ImportService(repository)
        try:
            with st.spinner("Dateien werden geprüft …"):
                if source == "MVTec-Schrauben":
                    if uploads:
                        uploads[0].seek(0)
                    prepared = service.prepare_screw(
                        project_id,
                        actor=actor,
                        upload=Upload(uploads[0].name, uploads[0]) if uploads else None,
                    )
                elif source == "Dateien":
                    for upload in uploads:
                        upload.seek(0)
                    prepared = service.prepare(
                        project_id,
                        [Upload(upload.name, upload) for upload in uploads],
                        actor=actor,
                        options=ImportOptions(mode="images") if structure else options,
                    )
                elif effective_source == "Kaggle":
                    prepared = service.prepare_kaggle(
                        project_id,
                        url,
                        actor=actor,
                        options=ImportOptions(mode="images") if structure else options,
                    )
                elif effective_source == "Hugging Face":
                    prepared = service.prepare_huggingface(
                        project_id,
                        url,
                        actor=actor,
                        selection=hf_selection,
                        revision=hf_revision,
                        options=ImportOptions(mode="images") if structure else options,
                    )
                else:
                    prepared = service.prepare_https(
                        project_id,
                        url,
                        actor=actor,
                        options=ImportOptions(mode="images") if structure else options,
                    )
                st.session_state["import_inventory"] = prepared.inventory
                st.session_state["import_preview"] = prepared
                st.session_state["import_structure_only"] = structure
        except (ImportValidationError, DuplicateConflictError) as exc:
            st.error(str(exc))
    _preview(actor)
    if records:
        with st.expander("Gespeicherte Bilder"):
            st.dataframe(
                [
                    {
                        "Datei": record.original_name,
                        "Status": record.annotation.label.display_name,
                        "Bestätigt": record.annotation.confirmed,
                        "Boxen": len(record.annotation.boxes),
                        "Split": record.source_split or "Noch nicht zugeteilt",
                    }
                    for record in records
                ],
                hide_index=True,
                width="stretch",
            )
