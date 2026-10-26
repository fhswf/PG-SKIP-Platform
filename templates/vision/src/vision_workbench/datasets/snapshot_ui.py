"""Dataset version controls for the dedicated training page."""

import streamlit as st

from vision_workbench.core.access import Principal
from vision_workbench.datasets.snapshots import DatasetVersion, SnapshotService
from vision_workbench.datasets.splitting import SplitSettings, plan_split
from vision_workbench.storage.repository import Repository


def dataset_versions(
    repository: Repository, project_id: str, actor: Principal
) -> DatasetVersion | None:
    """Preview deterministic splits, publish snapshots and verify selected versions."""
    st.subheader("Datensatz-Versionen")
    st.caption(
        "Eine Version hält Bilder, bestätigte Labels und Splits für spätere Trainingsläufe fest. Weitere Labeländerungen verändern diese Version nicht."
    )
    with st.expander("Neue Version vorbereiten", expanded=True):
        left, middle, right = st.columns(3)
        seed = left.number_input(
            "Split-Seed", min_value=0, max_value=4294967295, value=42, step=1
        )
        validation = middle.number_input(
            "Validation-Anteil (%)", min_value=1, max_value=80, value=20, step=1
        )
        test = right.number_input(
            "Test-Anteil (%)", min_value=0, max_value=80, value=20, step=1
        )
        st.caption(
            "Vorhandene Test- und Validation-Splits bleiben erhalten. Aus importierten Trainingsbildern wird ausschließlich Validation abgeteilt. Kleine Klassen erfordern Rundungen."
        )
        try:
            settings = SplitSettings(int(seed), validation / 100, test / 100)
            plan = plan_split(repository.list_images(project_id, actor=actor), settings)
        except ValueError as exc:
            st.info(str(exc))
        else:
            st.dataframe(
                [
                    {
                        "Split": split,
                        "Fehlerfrei": counts["good"],
                        "Ausschuss": counts["bad"],
                    }
                    for split, counts in plan.counts.items()
                ],
                hide_index=True,
                width="stretch",
            )
            for warning in plan.warnings:
                st.warning(warning)
            if st.button("Datensatz-Version erstellen", type="primary"):
                try:
                    with st.spinner("Bilder und Labels werden versioniert …"):
                        version = SnapshotService(repository).create(
                            project_id, settings, actor=actor
                        )
                except ValueError as exc:
                    st.error(str(exc))
                else:
                    st.success(
                        f"Datensatz-Version {version.id[:12]} gespeichert ({version.image_count} Bilder)."
                    )
    service = SnapshotService(repository)
    versions = service.list_versions(project_id, actor=actor)
    if not versions:
        st.caption("Noch keine gespeicherten Datensatz-Versionen.")
        return
    selected = st.selectbox(
        "Gespeicherte Version",
        versions,
        format_func=lambda version: (
            f"{version.id[:12]} · {version.image_count} Bilder · {version.created_at[:19]}"
        ),
        key=f"snapshot_{project_id}",
    )
    st.caption(
        "Prüft Manifest, Bilder, YOLO-Labels und Konfiguration anhand von SHA-256 und "
        "Dateigrößen auf fehlende, veränderte oder zusätzliche Dateien. Läuft auch "
        "automatisch vor Training und Export; bewertet keine Label- oder Modellqualität."
    )
    if st.button("Integrität prüfen"):
        try:
            with st.spinner("Prüfsummen werden verglichen …"):
                verified = service.verify(selected.id, actor=actor)
        except (ValueError, OSError):
            st.error(
                "Die Datensatz-Version ist unvollständig oder verändert. Sie darf nicht für Training verwendet werden."
            )
        else:
            st.success("Manifest und alle Bild- und Labeldateien sind unverändert.")
            st.download_button(
                "Manifest herunterladen",
                (verified.path / "manifest.json").read_bytes(),
                file_name=f"dataset-{selected.id[:12]}.json",
                mime="application/json",
            )

    from vision_workbench.platform_storage.ui import export_controls

    export_controls(repository, actor, "dataset", selected.id)
    return selected
