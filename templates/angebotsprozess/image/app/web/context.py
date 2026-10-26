"""Shared request helpers and explicit dependencies for the web endpoints."""
from __future__ import annotations

from dataclasses import dataclass
import sqlite3
from typing import TYPE_CHECKING, Annotated

from fastapi import Header, HTTPException
from fastapi.templating import Jinja2Templates

from ..config import Settings
from ..db import Database

if TYPE_CHECKING:
    from ..processing import ProcessingService


@dataclass(frozen=True)
class AppContext:
    settings: Settings
    database: Database
    templates: Jinja2Templates
    processing: ProcessingService

    def user(self, x_forwarded_user: Annotated[str | None, Header()] = None,
             x_user: Annotated[str | None, Header()] = None) -> str:
        return (x_forwarded_user or x_user or self.settings.default_user).strip().lower()

    @staticmethod
    def get_process(connection: sqlite3.Connection, process_id: int, owner: str) -> sqlite3.Row:
        process = connection.execute("SELECT * FROM offer_processes WHERE id=? AND owner=?", (process_id, owner)).fetchone()
        if not process:
            raise HTTPException(404, "Vorgang nicht gefunden")
        return process

    @staticmethod
    def get_document_template(connection: sqlite3.Connection, template_id: int, owner: str) -> sqlite3.Row:
        template = connection.execute(
            "SELECT t.*, COUNT(p.id) AS usage_count FROM document_templates t "
            "LEFT JOIN offer_processes p ON p.selected_template_id=t.id "
            "WHERE t.id=? AND t.owner=? GROUP BY t.id",
            (template_id, owner),
        ).fetchone()
        if not template:
            raise HTTPException(404, "Vorlage nicht gefunden")
        return template
