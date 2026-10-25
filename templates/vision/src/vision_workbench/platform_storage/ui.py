"""Explicit browser downloads; no platform APIs or storage credentials."""

import streamlit as st

from vision_workbench.auth.ui import recheck_actor
from vision_workbench.core.access import require_developer
from vision_workbench.platform_storage.exports import (
    MAX_TRANSFER,
    dataset_export,
    dataset_export_plan,
    model_export,
)
from vision_workbench.training.service import TrainingService


def export_controls(repository, actor, kind, identifier):
    with st.expander(
        "Datensatz herunterladen" if kind == "dataset" else "Modell herunterladen"
    ):
        st.caption(
            "Download auf deinen Rechner. Anschließend kannst du die Datei in der "
            "Plattform-Dateiablage in dein Home hochladen und dort teilen. "
            "Die direkte Kopie ins Home ist derzeit nicht verfügbar. Maximal 128 MiB je Download. "
            "Große Datensätze werden in einzeln importierbare ZIP-Teile aufgeteilt. "
            "Alle Teile in dasselbe Zielprojekt importieren; Bilder, Labels und Splits bleiben erhalten."
        )
        key = (actor, kind, identifier)
        try:
            actor = recheck_actor(actor)
            if kind == "dataset":
                require_developer(actor)
            else:
                TrainingService(repository).get_model(identifier, actor=actor)
            part_index = 0
            parts = None
            if kind == "dataset":
                plan_key = f"export_plan_{identifier}"
                if st.button(
                    "Exportübersicht prüfen", key=f"export_overview_{identifier}"
                ):
                    with st.spinner("Datensatz-Version wird geprüft …"):
                        st.session_state[plan_key] = (
                            actor,
                            dataset_export_plan(repository, identifier, actor),
                        )
                cached = st.session_state.get(plan_key)
                if cached and cached[0] == actor:
                    parts = cached[1]
                    part_index = st.selectbox(
                        "ZIP-Teil",
                        range(len(parts)),
                        format_func=lambda i: (
                            f"Teil {i + 1} von {len(parts)} · {parts[i].images} Bilder · "
                            f"höchstens {parts[i].estimated_bytes / 1024**2:.1f} MiB"
                        ),
                        key=f"export_part_{identifier}",
                    )
                    key = (actor, kind, identifier, part_index)
                    st.caption(
                        "Nur der ausgewählte Teil wird vorbereitet. Nach dem Download die weiteren Teile wählen."
                    )
            if st.button(
                "Download vorbereiten",
                key=f"prepare_export_{kind}_{identifier}",
                disabled=kind == "dataset" and not parts,
            ):
                st.session_state.pop("artifact_download", None)
                with st.spinner("Datei wird geprüft und vorbereitet …"):
                    if kind == "dataset":
                        with dataset_export(
                            repository, identifier, actor, part_index=part_index
                        ) as source:
                            data = _read_download(source)
                    else:
                        data = _read_download(
                            model_export(repository, identifier, actor)
                        )
                # Cache only one explicitly requested download per browser session.
                # Authentication clears session data when the identity changes.
                st.session_state["artifact_download"] = (key, data)
            prepared = st.session_state.get("artifact_download")
            if prepared is not None and prepared[0] == key:
                if kind == "model":
                    label = "Modell als .pt herunterladen"
                elif parts and len(parts) > 1:
                    label = f"ZIP-Teil {part_index + 1} herunterladen"
                else:
                    label = "YOLO-Datensatz als ZIP herunterladen"
                st.download_button(
                    label,
                    data=prepared[1],
                    file_name=f"{kind}-{identifier[:12]}"
                    + (
                        f"-part-{part_index + 1:03d}"
                        if parts and len(parts) > 1
                        else ""
                    )
                    + (".zip" if kind == "dataset" else ".pt"),
                    mime="application/zip"
                    if kind == "dataset"
                    else "application/octet-stream",
                    key=f"download_{kind}_{identifier}",
                    on_click="ignore",
                )
        except (ValueError, PermissionError, OSError, KeyError) as exc:
            st.session_state.pop("artifact_download", None)
            st.error(
                str(exc)
                if isinstance(exc, ValueError)
                else "Datei konnte nicht bereitgestellt werden."
            )


def _read_download(source):
    with source.open("rb") as stream:
        data = stream.read(MAX_TRANSFER + 1)
    if len(data) > MAX_TRANSFER:
        raise ValueError("Datei zu groß für einen Download (128 MiB).")
    return data
