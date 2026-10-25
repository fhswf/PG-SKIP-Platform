"""Developer page for fixed datasets, training runs and the model lifecycle."""

import streamlit as st

from vision_workbench.core.access import Principal, require_developer
from vision_workbench.datasets.snapshot_ui import dataset_versions
from vision_workbench.storage.repository import Repository
from vision_workbench.training.ui import training_controls
from vision_workbench.ui.projects import select_project


def training_page(repository: Repository, actor: Principal) -> None:
    """Train confirmed labels and manage runs/models independently of the editor."""
    require_developer(actor)
    st.header("Trainieren")
    st.caption(
        "Bestätigte Labels versionieren, Training starten, Laufprotokolle vergleichen und Modelle bewerten, freigeben oder herunterladen."
    )
    project_id = select_project(repository, actor)
    if project_id is not None:
        version = dataset_versions(repository, project_id, actor)
        st.divider()
        training_controls(repository, project_id, actor, version)
