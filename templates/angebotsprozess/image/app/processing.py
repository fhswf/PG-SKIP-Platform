from __future__ import annotations

from collections.abc import Callable
import logging
import secrets
import sqlite3
import threading

from fastapi import HTTPException

from .calculation.selection import calculation_context, ensure_planning
from .config import Settings
from .db import Database, now
from .documents.extraction import extract_text
from .documents.generation import (
    create_bom_xlsx,
    create_offer_docx,
    create_technical_docx,
    initial_sections,
    safe_slug,
)
from .intelligence.analysis import analyze_requirements
from .intelligence.workflow import produce_explanation, queue_explanation
from .intelligence.technical import build_inputs, get_description, prepare_description


class ProcessingService:
    """Run document processing and build the resulting offer documents."""

    def __init__(
        self,
        settings: Settings,
        database: Database,
        get_process: Callable[[sqlite3.Connection, int, str], sqlite3.Row],
    ) -> None:
        self.settings = settings
        self.database = database
        self.get_process = get_process
        self.stop_event = threading.Event()

    def initialize(self) -> None:
        settings = self.settings
        database = self.database
        for folder in (settings.data_dir / "uploads", settings.data_dir / "exports", settings.data_dir / "templates", settings.data_dir / "internal"):
            folder.mkdir(parents=True, exist_ok=True)
        database.initialize()

    def worker(self) -> None:
        settings = self.settings
        database = self.database
        stop_event = self.stop_event
        while not stop_event.wait(1):
            with database.connect() as connection:
                job = connection.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
                if not job:
                    continue
                if job['job_type'] == 'price_explanation':
                    process_row = connection.execute('SELECT owner FROM offer_processes WHERE id=?', (job['process_id'],)).fetchone()
                    if not process_row:
                        continue
                    process_owner = process_row['owner']
                    connection.execute("UPDATE jobs SET status='running',updated_at=? WHERE id=?", (now(), job['id']))
            if job['job_type'] == 'price_explanation':
                try:
                    saved = produce_explanation(database, settings, job['process_id'], process_owner)
                    with database.connect() as connection:
                        connection.execute("UPDATE jobs SET status='completed',updated_at=? WHERE id=?", (now(), job['id']))
                    if not saved:
                        queue_explanation(database, job['process_id'], process_owner)
                except Exception:
                    with database.connect() as connection:
                        connection.execute("UPDATE jobs SET status='failed',error='Die Preisberechnung konnte nicht erläutert werden.',updated_at=? WHERE id=?", (now(), job['id']))
                continue
            with database.connect() as connection:
                automatic = job["job_type"] == "full_process"
                running_status = "Automatische Verarbeitung läuft" if automatic else "Analyse läuft"
                connection.execute("UPDATE jobs SET status='running', updated_at=? WHERE id=?", (now(), job["id"]))
                connection.execute("UPDATE offer_processes SET status=?, updated_at=? WHERE id=?", (running_status, now(), job["process_id"]))
            try:
                with database.connect() as connection:
                    rows = connection.execute("SELECT * FROM documents WHERE process_id=? ORDER BY id", (job["process_id"],)).fetchall()
                documents = []
                for row in rows:
                    path = settings.data_dir / "uploads" / row["stored_name"]
                    text = extract_text(path)
                    with database.connect() as connection:
                        connection.execute("UPDATE documents SET extraction_status='extrahiert', extracted_text=? WHERE id=?", (text, row["id"]))
                    documents.append({"id": row["id"], "name": row["original_name"], "text": text})
                analysis_result = analyze_requirements(settings, documents)
                extracted = analysis_result.requirements
                with database.connect() as connection:
                    connection.execute("DELETE FROM requirements WHERE process_id=?", (job["process_id"],))
                    stamp = now()
                    for item in extracted:
                        connection.execute(
                            "INSERT INTO requirements(process_id, document_id, category, requirement_text, source_locator, confidence, kind, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (job["process_id"], item["document_id"], item["category"], item["text"], item["source_locator"], item["confidence"], item["kind"], stamp, stamp),
                        )
                    database.audit(connection, job["process_id"], "system", "Analyse abgeschlossen", f"{len(extracted)} Anforderungen")
                    if automatic:
                        connection.execute("UPDATE requirements SET approved=1, updated_at=? WHERE process_id=?", (stamp, job["process_id"]))
                        database.audit(connection, job["process_id"], "system", "Anforderungen automatisch freigegeben", f"{len(extracted)} Anforderungen")
                    else:
                        connection.execute(
                            "UPDATE jobs SET status='completed', result_mode=?, warning=?, error=NULL, updated_at=? WHERE id=?",
                            (analysis_result.mode, analysis_result.warning, stamp, job["id"]),
                        )
                        connection.execute("UPDATE offer_processes SET status='Anforderungen zu prüfen', updated_at=? WHERE id=?", (stamp, job["process_id"]))
                if automatic:
                    with database.connect() as connection:
                        process_owner = connection.execute("SELECT owner FROM offer_processes WHERE id=?", (job["process_id"],)).fetchone()[0]
                    self.generate_outputs(job["process_id"], process_owner, job["template_id"], automatic=True)
                    self.refresh_exports(job["process_id"])
                    # Queue first so polling cannot miss the following explanation.
                    try:
                        queue_explanation(database, job['process_id'], process_owner)
                    except Exception:
                        logging.getLogger(__name__).exception('Preiserklärung konnte nicht eingeplant werden')

                    with database.connect() as connection:
                        completed_at = now()
                        connection.execute(
                            "UPDATE jobs SET status='completed', result_mode=?, warning=?, error=NULL, updated_at=? WHERE id=?",
                            (analysis_result.mode, analysis_result.warning, completed_at, job["id"]),
                        )
                        connection.execute("UPDATE offer_processes SET status='Entwurf erstellt', updated_at=? WHERE id=?", (completed_at, job["process_id"]))
                        database.audit(connection, job["process_id"], "system", "Entwürfe automatisch erstellt")
                        database.audit(connection, job["process_id"], "system", "Automatische Verarbeitung abgeschlossen")
            except Exception as exc:
                with database.connect() as connection:
                    connection.execute("UPDATE jobs SET status='failed', error=?, updated_at=? WHERE id=?", (str(exc)[:1000], now(), job["id"]))
                    failure_status = "Automatische Verarbeitung fehlgeschlagen" if job["job_type"] == "full_process" else "Analyse fehlgeschlagen"
                    connection.execute("UPDATE offer_processes SET status=?, updated_at=? WHERE id=?", (failure_status, now(), job["process_id"]))

    def refresh_exports(self, process_id: int, *, force_technical: bool = False):
        description = prepare_description(self.database, self.settings, process_id, force=force_technical)
        self.render_exports(process_id)
        return description

    def render_exports(self, process_id: int) -> None:
        settings = self.settings
        database = self.database
        with database.connect() as connection:
            process_row = connection.execute("SELECT * FROM offer_processes WHERE id=?", (process_id,)).fetchone()
            section_rows = connection.execute("SELECT * FROM draft_sections WHERE process_id=? ORDER BY sort_order", (process_id,)).fetchall()
            artifact_rows = connection.execute("SELECT * FROM generated_artifacts WHERE process_id=?", (process_id,)).fetchall()
            template_row = connection.execute("SELECT * FROM document_templates WHERE id=?", (process_row["selected_template_id"],)).fetchone() if process_row["selected_template_id"] else None
            calculation_data = calculation_context(connection, process_id, process_row['owner'], process_row['currency'])
            technical_inputs = build_inputs(dict(process_row), {row['section_type']: dict(row) for row in section_rows},
                                           calculation_data['calculation_bom'],
                                           calculation_data['solution_plans'])
            technical_description = get_description(connection, process_id, technical_inputs)
        sections = {row["section_type"]: dict(row) for row in section_rows}
        if set(sections) != {"material", "commercial", "customer"}:
            raise RuntimeError("Entwurfsabschnitte sind unvollständig")
        artifacts = {row["artifact_type"]: row for row in artifact_rows}
        process = dict(process_row)
        items = calculation_data['calculation_bom']
        create_offer_docx(process, sections, settings.data_dir / "exports" / artifacts["Angebot"]["stored_name"], settings.data_dir / "templates" / template_row["stored_name"] if template_row else None, items, calculation=calculation_data['calculation'], cost_lines=calculation_data['cost_lines'], solution_plans=calculation_data['solution_plans'])
        create_technical_docx(process, sections, settings.data_dir / "exports" / artifacts["Technische Beschreibung"]["stored_name"], solution_plans=calculation_data['solution_plans'], calculation=calculation_data['calculation'], technical_description=technical_description)
        create_bom_xlsx(process, items, settings.data_dir / "exports" / artifacts["Materialvorschlag"]["stored_name"], calculation=calculation_data['calculation'], cost_lines=calculation_data['cost_lines'])

    def generate_outputs(self, process_id: int, owner: str, template_id: int | None = None, automatic: bool = False) -> None:
        settings = self.settings
        database = self.database
        get_process = self.get_process
        with database.connect() as connection:
            process_row = get_process(connection, process_id, owner)
            allowed_statuses = {"Anforderungen freigegeben", "Entwurf erstellt"}
            if automatic:
                allowed_statuses.add("Automatische Verarbeitung läuft")
            if process_row["status"] not in allowed_statuses:
                raise HTTPException(409, "Anforderungen müssen zuerst freigegeben werden")
            requirement_rows = connection.execute(
                "SELECT * FROM requirements WHERE process_id=? AND approved=1 ORDER BY category, id",
                (process_id,),
            ).fetchall()
            if not requirement_rows:
                raise HTTPException(409, "Es liegen keine freigegebenen Anforderungen vor")
            template_row = connection.execute(
                "SELECT * FROM document_templates WHERE id=? AND owner=?",
                (template_id, owner),
            ).fetchone() if template_id is not None else None
            if template_id is not None and not template_row:
                raise HTTPException(404, "Vorlage nicht gefunden")
        process = dict(process_row)
        requirements = [dict(row) for row in requirement_rows]
        prefix = f"{safe_slug(process['offer_number'])}-{secrets.token_hex(4)}"
        outputs = [
            ("Angebot", f"Angebot-{safe_slug(process['offer_number'])}.docx", settings.data_dir / "exports" / f"{prefix}-angebot.docx"),
            ("Technische Beschreibung", f"Technik-{safe_slug(process['offer_number'])}.docx", settings.data_dir / "exports" / f"{prefix}-technik.docx"),
            ("Materialvorschlag", f"Material-{safe_slug(process['offer_number'])}.xlsx", settings.data_dir / "exports" / f"{prefix}-material.xlsx"),
        ]
        with database.connect() as connection:
            stamp = now()
            old_artifacts = connection.execute("SELECT stored_name FROM generated_artifacts WHERE process_id=?", (process_id,)).fetchall()
            connection.execute("DELETE FROM generated_artifacts WHERE process_id=?", (process_id,))
            connection.execute("DELETE FROM draft_sections WHERE process_id=?", (process_id,))
            for section in initial_sections(process, requirements):
                connection.execute("INSERT INTO draft_sections(process_id, section_type, title, content, sort_order, updated_at) VALUES (?, ?, ?, ?, ?, ?)", (process_id, section["section_type"], section["title"], section["content"], section["sort_order"], stamp))
            for artifact_type, filename, path in outputs:
                connection.execute("INSERT INTO generated_artifacts(process_id, artifact_type, filename, stored_name, created_at) VALUES (?, ?, ?, ?, ?)", (process_id, artifact_type, filename, path.name, stamp))
            connection.execute("UPDATE offer_processes SET selected_template_id=?, updated_at=? WHERE id=?", (template_id, stamp, process_id))
            ensure_planning(connection, process_id, owner, process['currency'])
        for old in old_artifacts:
            (settings.data_dir / "exports" / old["stored_name"]).unlink(missing_ok=True)
        if not automatic:
            self.refresh_exports(process_id)
            with database.connect() as connection:
                connection.execute("UPDATE offer_processes SET status='Entwurf erstellt', updated_at=? WHERE id=?", (now(), process_id))
                database.audit(connection, process_id, owner, "Entwürfe erstellt")
