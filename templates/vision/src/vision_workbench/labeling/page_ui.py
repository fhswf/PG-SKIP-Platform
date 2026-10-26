"""Developer page for image review, manual labels and model-assisted prelabeling."""

import streamlit as st

from vision_workbench.core.access import Principal, require_developer
from vision_workbench.labeling.ui import labeling
from vision_workbench.storage.repository import Repository
from vision_workbench.ui.projects import select_project


def labeling_page(repository: Repository, actor: Principal) -> None:
    """Edit the current image collection without rendering training controls."""
    require_developer(actor)
    st.header("Labeln")
    st.caption(
        "Bilder prüfen, Gut/Ausschuss zuordnen und Fehlerboxen bestätigen. Danach unter Trainieren eine Datensatz-Version erstellen."
    )
    project_id = select_project(repository, actor)
    if project_id is not None:
        labeling(repository, project_id, actor)
