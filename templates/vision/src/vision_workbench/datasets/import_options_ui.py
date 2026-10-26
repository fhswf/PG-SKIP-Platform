"""Import settings shared by local and remote dataset sources."""

import streamlit as st

from vision_workbench.datasets.formats.options import ImportOptions
from vision_workbench.ui.state import clear_preview


def import_options():
    names = {
        "Automatisch erkennen": "auto",
        "Nur Bilder / ungelabelt": "images",
        "Labels aus Ordnernamen": "folders",
        "YOLO": "yolo",
        "MVTec-Defektmasken": "mvtec",
        "Eigene Bild-/Maskenpaare": "masks",
        "CSV": "csv",
    }
    mode = names[
        st.selectbox("Vorlabeling beim Import", list(names), on_change=clear_preview)
    ]
    st.caption(
        "Zuerst Struktur ansehen, dann Verfahren und Zuordnung festlegen und eine neue Vorschau erstellen. Dateinamen allein erzeugen keine Labels."
    )
    values = {"mode": mode}
    if mode in {"images", "folders", "masks", "csv"}:
        values["image_root"] = st.text_input(
            "Bildordner relativ zur Archivwurzel (leer: alle)", on_change=clear_preview
        ).strip("/")
        values["mask_root"] = st.text_input(
            "Maskenordner ausschließen / zuordnen", on_change=clear_preview
        ).strip("/")
    if mode in {"folders", "csv"}:
        values["good_folders"] = tuple(
            s.strip()
            for s in st.text_input(
                "Gut-Namen (kommagetrennt)",
                "good,ok,fehlerfrei",
                on_change=clear_preview,
            ).split(",")
            if s.strip()
        )
        values["bad_folders"] = tuple(
            s.strip()
            for s in st.text_input(
                "Ausschuss-Namen (kommagetrennt)",
                "bad,defect,ausschuss",
                on_change=clear_preview,
            ).split(",")
            if s.strip()
        )
    if mode == "masks":
        values["mask_suffix"] = st.text_input(
            "Maskensuffix vor .png", "_mask", on_change=clear_preview
        )
        st.caption(
            "Gleiche Unterordner relativ zu Bild- und Maskenwurzel: bilder/a/001.png → masken/a/001_mask.png. Binäre PNG-Masken mit passenden Abmessungen; eine umschließende Box je Maske."
        )
    if mode in {"yolo", "csv"}:
        inventory = st.session_state.get("import_inventory", ())
        suffixes = (".csv",) if mode == "csv" else (".yaml", ".yml")
        candidates = [name for name in inventory if name.lower().endswith(suffixes)]
        if candidates:
            values["annotation_file"] = st.selectbox(
                "Gefundene Annotationsdatei",
                ["", *candidates],
                format_func=lambda name: name or "Automatisch / noch nicht ausgewählt",
                on_change=clear_preview,
            )
        else:
            values["annotation_file"] = st.text_input(
                "Annotationsdatei relativ zur Archivwurzel",
                help="Zuerst Struktur ansehen, um Dateien auswählen zu können. YOLO: optional konkrete data.yaml wählen. CSV: vollständigen Pfad angeben.",
                on_change=clear_preview,
            )
    if mode == "csv":
        values["image_column"] = st.text_input(
            "CSV-Bildspalte", "filename", on_change=clear_preview
        )
        values["label_column"] = st.text_input(
            "CSV-Labelspalte", "label", on_change=clear_preview
        )
        values["delimiter"] = {"Komma": ",", "Semikolon": ";", "Tab": "\t"}[
            st.selectbox(
                "CSV-Trennzeichen",
                ["Komma", "Semikolon", "Tab"],
                on_change=clear_preview,
            )
        ]
        raw = st.text_input(
            "Boxspalten: x_min,y_min,x_max,y_max (optional)", on_change=clear_preview
        )
        values["box_columns"] = (
            tuple(v.strip() for v in raw.split(",")) if raw.strip() else ()
        )
        values["coordinates"] = {"Normalisiert (0–1)": "normalized", "Pixel": "pixels"}[
            st.selectbox(
                "Boxkoordinaten",
                ["Normalisiert (0–1)", "Pixel"],
                on_change=clear_preview,
            )
        ]
        st.caption(
            "Bildpfade relativ zum Bildordner; UTF-8 mit Kopfzeile. Mehrere Zeilen pro Bild erlauben mehrere Boxen. Ausschuss ohne Boxen bleibt ein Entwurf."
        )
    if mode in {"auto", "yolo", "masks", "csv"}:
        values["missing_good"] = st.checkbox(
            "Fehlende Annotationen ausdrücklich als Gut behandeln",
            value=False,
            on_change=clear_preview,
        )
    if mode in {"auto", "mvtec"}:
        st.info(
            "MVTec-Strukturen mit ground_truth werden inklusive Masken erkannt. Originalsplits werden dafür neu aufgeteilt, damit Fehlerbilder auch ins Training kommen."
        )
    return ImportOptions(**values)
