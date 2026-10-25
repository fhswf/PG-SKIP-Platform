"""Authenticate once per rerun and route role-visible Vision workspaces.

Dataset preparation and labeling call repository-backed services; training runs
in a separate worker. Model use exposes uploads and the transient browser stream.
"""

from __future__ import annotations

import sqlite3

import streamlit as st

from vision_workbench.auth.ui import authenticated_actor, identity_badge
from vision_workbench.core.access import Role
from vision_workbench.core.config import Settings
from vision_workbench.storage.database import Database
from vision_workbench.storage.repository import Repository
from vision_workbench.ui.howto import howto_page
from vision_workbench.ui.state import clear_preview


def main() -> None:
    """Authenticate, choose role-visible pages and connect them to the shared repository."""
    st.set_page_config(
        page_title="Vision Quality Workbench", page_icon="🔎", layout="wide"
    )
    title_column, identity_column = st.columns([4, 1])
    with title_column:
        st.title("Vision Quality Workbench")
        st.caption("Industrielle Bildprüfung · Entwicklungsversion 0.3.1")
    try:
        settings = Settings.from_env()
    except ValueError:
        st.error(
            "Die Anwendungskonfiguration ist ungültig. Bitte den Betreiber kontaktieren."
        )
        st.stop()
    actor = authenticated_actor(settings)
    with identity_column:
        identity_badge(actor, settings)
    pages = (
        ["Datensatz", "Labeln", "Trainieren", "Modell nutzen", "Howto"]
        if actor.role is Role.DEVELOPER
        else ["Modell nutzen", "Howto"]
    )
    page = st.sidebar.radio("Arbeitsbereich", pages, on_change=clear_preview)
    if page == "Howto":
        howto_page(actor)
        return
    try:
        repository = Repository(Database(settings.database_path))
        if page == "Datensatz":
            from vision_workbench.datasets.ui import render_dataset

            render_dataset(repository, actor)
        elif page == "Labeln":
            from vision_workbench.labeling.page_ui import labeling_page

            labeling_page(repository, actor)
        elif page == "Trainieren":
            from vision_workbench.training.page_ui import training_page

            training_page(repository, actor)
        else:
            from vision_workbench.inference.ui import inference_page

            inference_page(repository, actor)
    except (OSError, sqlite3.Error):
        st.error(
            "Der Datenspeicher ist derzeit nicht verfügbar. Bitte den Betreiber kontaktieren."
        )
