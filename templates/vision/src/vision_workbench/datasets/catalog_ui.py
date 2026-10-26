"""Fragment-scoped live search with explicit selection and optional public previews."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import streamlit as st
from PIL import Image, UnidentifiedImageError

from vision_workbench.core.errors import ImportValidationError
from vision_workbench.datasets.sources.catalog import (
    dataset_page,
    huggingface_files,
    huggingface_sample,
    read_public,
    search_datasets,
)
from vision_workbench.ui.state import clear_preview


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def _search(provider, query, page):
    if provider == "Hugging Face":
        return _hf_search_window(query)[(page - 1) * 10 : page * 10]
    return search_datasets(provider, query, page)


@st.cache_data(ttl=300, max_entries=32, show_spinner=False)
def _hf_search_window(query):
    return search_datasets("Hugging Face", query, page_size=100)


def _turn_page(key, step):
    st.session_state[key] = min(10, max(1, st.session_state.get(key, 1) + step))


@st.cache_data(ttl=300, max_entries=32, show_spinner=False)
def _files(reference, revision):
    return huggingface_files(reference, revision)


def _preview_bytes(url):
    data = read_public(url, maximum=4 * 1024 * 1024, timeout=15)
    with Image.open(BytesIO(data)) as image:
        if image.width * image.height > 4_000_000:
            raise ImportValidationError("Vorschaubild zu groß.")
        image.thumbnail((320, 240))
        output = BytesIO()
        image.convert("RGB").save(output, format="JPEG")
    return output.getvalue()


@st.cache_data(ttl=120, max_entries=32, show_spinner=False)
def _thumbnail(url):
    return _preview_bytes(url)


def _hf_preview(reference):
    try:
        url = huggingface_sample(reference)
        return _preview_bytes(url) if url else None
    except (
        ImportValidationError,
        OSError,
        ValueError,
        KeyError,
        TypeError,
        Image.DecompressionBombError,
    ):
        return None


@st.cache_data(ttl=120, max_entries=32, show_spinner=False)
def _hf_previews(references):
    # Only plain network/image operations run off-thread; no Streamlit calls.
    with ThreadPoolExecutor(max_workers=3) as executor:
        return dict(zip(references, executor.map(_hf_preview, references)))


def _image(url, caption):
    try:
        st.image(_thumbnail(url), caption=caption, width=220)
    except (ImportValidationError, OSError, UnidentifiedImageError, ValueError):
        st.caption("Kein Vorschaubild verfügbar.")


@st.fragment
def catalog_search(provider):
    """Typing reruns this fragment; only selection reruns the complete import page."""
    query = st.text_input(
        "Datensätze suchen",
        type="search",
        live="500ms",
        max_chars=100,
        key=f"catalog_query_{provider}",
        placeholder="z. B. screw, defect oder inspection",
    )
    st.caption(
        "Suche ohne API-Key. Downloads starten erst mit Struktur/Vorschau. URL oder ID unten bleibt möglich."
    )
    if not query or len(query.strip()) < 3:
        return
    page_key = f"catalog_page_{provider}_{query.strip()}"
    page = st.number_input(
        "Ergebnisseite",
        min_value=1,
        max_value=10,
        step=1,
        key=page_key,
        help="Bis zu zehn Seiten mit jeweils zehn Treffern. Neue Suchbegriffe beginnen auf Seite 1.",
    )
    try:
        with st.spinner("Datensätze suchen …"):
            hits = _search(provider, query, page)
    except ImportValidationError:
        st.warning("Suche nicht erreichbar. Bitte URL oder Dataset-ID direkt eingeben.")
        return
    if not hits:
        st.info(
            "Keine weiteren Datensätze auf dieser Seite. Zurückblättern oder Suchbegriff ändern."
        )
    previews = {}
    if provider == "Hugging Face" and hits:
        with st.spinner("Beispielbilder laden …"):
            previews = _hf_previews(
                tuple(hit.reference for hit in hits if not hit.gated)
            )
    previous, indicator, following = st.columns([1, 2, 1])
    previous.button(
        "← Vorherige Seite",
        disabled=page == 1,
        on_click=_turn_page,
        args=(page_key, -1),
        key=f"catalog_previous_{provider}",
    )
    indicator.caption(
        f"Seite {page} von maximal 10 · {len(hits)} Treffer (maximal 10 pro Seite)"
    )
    following.button(
        "Nächste Seite →",
        disabled=page == 10 or len(hits) < 10,
        on_click=_turn_page,
        args=(page_key, 1),
        key=f"catalog_next_{provider}",
    )
    columns = st.columns(2)
    for index, hit in enumerate(hits):
        with columns[index % 2]:
            with st.container(border=True):
                st.write(hit.title)
                st.caption(hit.reference)
                if hit.thumbnail:
                    _image(
                        hit.thumbnail, "Dataset-Titelbild; kein geprüftes Beispielbild"
                    )
                elif previews.get(hit.reference):
                    st.image(
                        previews[hit.reference],
                        caption="Beispielbild vom Anbieter; Importvorschau prüfen",
                        width=220,
                    )
                else:
                    st.caption(
                        "Für dieses Dataset ist kein öffentliches Beispielbild verfügbar."
                    )
                st.link_button(
                    "Dataset-Seite öffnen ↗", dataset_page(provider, hit.reference)
                )
                if hit.description:
                    st.text(hit.description)
                st.caption(
                    f"Lizenz: {hit.license}"
                    + (f" · Version {hit.version}" if hit.version else "")
                )
                if hit.gated:
                    st.caption(
                        "Zugangsbeschränkt: wird vom öffentlichen Hugging-Face-Import nicht unterstützt."
                    )
                if st.button(
                    "Datensatz auswählen",
                    key=f"catalog_select_{provider}_{hit.reference}",
                    disabled=hit.gated,
                ):
                    reference = hit.reference
                    if provider == "Kaggle" and hit.version:
                        reference += f"/versions/{hit.version}"
                    st.session_state[f"catalog_reference_{provider}"] = reference
                    if provider == "Hugging Face":
                        st.session_state["catalog_hf_selection"] = ""
                    clear_preview()
                    st.rerun(scope="app")


def huggingface_details(reference, revision):
    """Optional metadata inspection precedes downloads; stale details are hidden."""
    if not reference:
        return
    if st.button("Details und Dateien ansehen"):
        try:
            with st.spinner("Dateiliste laden …"):
                st.session_state["catalog_hf_files"] = (
                    reference,
                    revision,
                    _files(reference, revision),
                )
        except ImportValidationError:
            st.warning("Dateiliste nicht verfügbar. Dataset-ID und Revision prüfen.")
    saved = st.session_state.get("catalog_hf_files")
    if saved and saved[:2] == (reference, revision):
        info = saved[2]
        st.caption(f"Commit: {info['sha']} · {info['file_count']} Dateien")
        if info["gated"]:
            st.warning(
                "Privat oder zugangsbeschränkt: öffentlicher Import nicht möglich."
            )
        if not info["supported"]:
            st.warning(
                "Keine importierbaren JPEG-/PNG-Bilder oder ZIP-/TAR-Dateien gefunden."
            )
        if info["parquet"]:
            st.caption("Parquet-Dateien sind vorhanden und werden nicht importiert.")
        choices = [""] + sorted(
            {name.split("/")[0] for name in info["files"] if "/" in name}
            | {name for name in info["files"] if name.lower().endswith(".zip")}
        )
        choice = st.selectbox(
            "Dateiauswahl",
            choices,
            format_func=lambda name: name or "Gesamtes Repository",
            key=f"catalog_file_choice_{reference}_{revision}",
        )
        if st.button("Dateiauswahl übernehmen"):
            st.session_state["catalog_pending_selection"] = choice
            clear_preview()
            st.rerun()
        with st.expander("Repository-Dateien (bis zu 200)"):
            st.code("\n".join(info["files"]), language=None)
    with st.expander("Beispielbild vom Anbieter"):
        st.caption(
            "Optionale Viewer-Vorschau; unabhängig vom gewählten Ordner/Commit. Die Importvorschau ist maßgeblich."
        )
        if st.button("Beispielbild laden"):
            try:
                with st.spinner("Beispielbild laden …"):
                    url = huggingface_sample(reference)
                    if url:
                        _image(url, "Beispiel aus dem Dataset Viewer")
                    else:
                        st.info("Für dieses Dataset ist keine Bildvorschau verfügbar.")
            except (ImportValidationError, KeyError, TypeError, ValueError):
                st.info("Für dieses Dataset ist keine Bildvorschau verfügbar.")
