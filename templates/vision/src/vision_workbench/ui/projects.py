"""Shared project selector so label and training pages keep the same context."""

import streamlit as st

from vision_workbench.core.access import Principal
from vision_workbench.storage.repository import Repository
from vision_workbench.ui.state import clear_preview


def select_project(repository: Repository, actor: Principal) -> str | None:
    """Select an accessible project with a stable widget key across developer pages."""
    projects = repository.list_projects(actor=actor)
    if not projects:
        st.info("Lege zuerst im Bereich Datensatz ein Projekt an.")
        return None
    names = {project.id: project.name for project in projects}
    return st.selectbox(
        "Projekt",
        list(names),
        format_func=names.get,
        key="project",
        on_change=clear_preview,
    )
