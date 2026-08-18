from __future__ import annotations

from contextlib import asynccontextmanager
from email.message import EmailMessage
from email.utils import parseaddr
from pathlib import Path
import hashlib
import mimetypes
import secrets
import smtplib
import sqlite3
import threading

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .analysis import REQUIREMENT_CATEGORIES, analyze_requirements, classify_category
from .config import Settings, load_settings
from .db import Database, now
from .extraction import ALLOWED_EXTENSIONS, extract_text
from .generation import SECTION_TITLES, create_bom_xlsx, create_offer_docx, create_technical_docx, initial_bom, initial_sections, safe_slug
from .pricing import parse_decimal, parse_price_entries
from .template_library import SUPPORTED_PLACEHOLDERS, preview_docx, validate_docx


BASE_DIR = Path(__file__).parent
STATUS_ORDER = ["Angelegt", "Dokumente hochladen", "Analyse läuft", "Anforderungen zu prüfen", "Anforderungen freigegeben", "Entwurf erstellt"]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    database = Database(settings.database_path)
    stop_event = threading.Event()

    def worker() -> None:
        while not stop_event.wait(1):
            with database.connect() as connection:
                job = connection.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
                if not job:
                    continue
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
                    generate_outputs(job["process_id"], process_owner, job["template_id"], automatic=True)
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

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        for folder in (settings.data_dir / "uploads", settings.data_dir / "exports", settings.data_dir / "templates", settings.data_dir / "internal"):
            folder.mkdir(parents=True, exist_ok=True)
        database.initialize()
        with database.connect() as connection:
            existing_requirements = connection.execute("SELECT id, category, requirement_text FROM requirements").fetchall()
            for requirement in existing_requirements:
                canonical_category = classify_category(requirement["requirement_text"], requirement["category"])
                if canonical_category != requirement["category"]:
                    connection.execute("UPDATE requirements SET category=?, updated_at=? WHERE id=?", (canonical_category, now(), requirement["id"]))
            process_ids = connection.execute("SELECT DISTINCT process_id FROM draft_sections").fetchall()
            legacy_types = {"offer", "technical", "scope", "customer", "options"}
            for process_id_row in process_ids:
                process_id = process_id_row[0]
                rows = connection.execute("SELECT * FROM draft_sections WHERE process_id=? ORDER BY sort_order", (process_id,)).fetchall()
                if not rows or not {row["section_type"] for row in rows}.issubset(legacy_types):
                    continue
                legacy = {row["section_type"]: row["content"] for row in rows}
                merged = {
                    "material": "\n\n".join(filter(None, (legacy.get("technical"), legacy.get("scope")))),
                    "commercial": "\n\n".join(filter(None, (legacy.get("offer"), legacy.get("options")))),
                    "customer": legacy.get("customer", ""),
                }
                fallbacks = {
                    "material": "Keine Materialanforderungen vorhanden.",
                    "commercial": "Keine kaufmännischen Anforderungen vorhanden.",
                    "customer": "Keine kundenseitigen Leistungen vorhanden.",
                }
                connection.execute("DELETE FROM draft_sections WHERE process_id=?", (process_id,))
                stamp = now()
                for sort_order, (section_type, title) in enumerate(SECTION_TITLES.items()):
                    connection.execute(
                        "INSERT INTO draft_sections(process_id, section_type, title, content, sort_order, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                        (process_id, section_type, title, merged[section_type] or fallbacks[section_type], sort_order, stamp),
                    )
        thread = threading.Thread(target=worker, name="analysis-worker", daemon=True)
        thread.start()
        yield
        stop_event.set()
        thread.join(timeout=3)

    app = FastAPI(title="SKIP Angebotsprozess", lifespan=lifespan)
    app.state.settings = settings
    app.state.database = database
    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
    templates = Jinja2Templates(directory=BASE_DIR / "templates")

    def user(x_forwarded_user: str | None, x_user: str | None) -> str:
        return (x_forwarded_user or x_user or settings.default_user).strip().lower()

    def get_process(connection: sqlite3.Connection, process_id: int, owner: str) -> sqlite3.Row:
        process = connection.execute("SELECT * FROM offer_processes WHERE id=? AND owner=?", (process_id, owner)).fetchone()
        if not process:
            raise HTTPException(404, "Vorgang nicht gefunden")
        return process

    def get_document_template(connection: sqlite3.Connection, template_id: int, owner: str) -> sqlite3.Row:
        template_row = connection.execute(
            "SELECT t.*, COUNT(p.id) AS usage_count FROM document_templates t "
            "LEFT JOIN offer_processes p ON p.selected_template_id=t.id "
            "WHERE t.id=? AND t.owner=? GROUP BY t.id",
            (template_id, owner),
        ).fetchone()
        if not template_row:
            raise HTTPException(404, "Vorlage nicht gefunden")
        return template_row

    def render_exports(process_id: int) -> None:
        with database.connect() as connection:
            process_row = connection.execute("SELECT * FROM offer_processes WHERE id=?", (process_id,)).fetchone()
            section_rows = connection.execute("SELECT * FROM draft_sections WHERE process_id=? ORDER BY sort_order", (process_id,)).fetchall()
            item_rows = connection.execute("SELECT * FROM bom_items WHERE process_id=? ORDER BY position, id", (process_id,)).fetchall()
            artifact_rows = connection.execute("SELECT * FROM generated_artifacts WHERE process_id=?", (process_id,)).fetchall()
            template_row = connection.execute("SELECT * FROM document_templates WHERE id=?", (process_row["selected_template_id"],)).fetchone() if process_row["selected_template_id"] else None
        sections = {row["section_type"]: dict(row) for row in section_rows}
        if set(sections) != {"material", "commercial", "customer"}:
            raise RuntimeError("Entwurfsabschnitte sind unvollständig")
        artifacts = {row["artifact_type"]: row for row in artifact_rows}
        process = dict(process_row)
        items = [dict(row) for row in item_rows]
        create_offer_docx(process, sections, settings.data_dir / "exports" / artifacts["Angebot"]["stored_name"], settings.data_dir / "templates" / template_row["stored_name"] if template_row else None, items)
        create_technical_docx(process, sections, settings.data_dir / "exports" / artifacts["Technische Beschreibung"]["stored_name"])
        create_bom_xlsx(process, items, settings.data_dir / "exports" / artifacts["Materialvorschlag"]["stored_name"])

    def generate_outputs(process_id: int, owner: str, template_id: int | None = None, automatic: bool = False) -> None:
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
            price_rows = connection.execute(
                "SELECT pe.* FROM price_entries pe JOIN internal_documents d ON d.id=pe.internal_document_id "
                "WHERE d.owner=? ORDER BY pe.id",
                (owner,),
            ).fetchall()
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
            connection.execute("DELETE FROM bom_items WHERE process_id=?", (process_id,))
            for section in initial_sections(process, requirements):
                connection.execute("INSERT INTO draft_sections(process_id, section_type, title, content, sort_order, updated_at) VALUES (?, ?, ?, ?, ?, ?)", (process_id, section["section_type"], section["title"], section["content"], section["sort_order"], stamp))
            for item in initial_bom(requirements, [dict(row) for row in price_rows], process["currency"]):
                connection.execute(
                    "INSERT INTO bom_items(process_id, position, category, description, quantity, unit, source_locator, unit_price, price_currency, price_source, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (process_id, item["position"], item["category"], item["description"], item["quantity"], item["unit"], item["source_locator"], item["unit_price"], item["price_currency"], item["price_source"], stamp),
                )
            for artifact_type, filename, path in outputs:
                connection.execute("INSERT INTO generated_artifacts(process_id, artifact_type, filename, stored_name, created_at) VALUES (?, ?, ?, ?, ?)", (process_id, artifact_type, filename, path.name, stamp))
            connection.execute("UPDATE offer_processes SET selected_template_id=?, updated_at=? WHERE id=?", (template_id, stamp, process_id))
        for old in old_artifacts:
            (settings.data_dir / "exports" / old["stored_name"]).unlink(missing_ok=True)
        render_exports(process_id)
        if not automatic:
            with database.connect() as connection:
                connection.execute("UPDATE offer_processes SET status='Entwurf erstellt', updated_at=? WHERE id=?", (now(), process_id))
                database.audit(connection, process_id, owner, "Entwürfe erstellt")

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @app.get("/healthz")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/readyz")
    def ready() -> dict:
        with database.connect() as connection:
            connection.execute("SELECT 1").fetchone()
        return {"status": "ready"}

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        with database.connect() as connection:
            processes = connection.execute("SELECT * FROM offer_processes WHERE owner=? ORDER BY updated_at DESC", (owner,)).fetchall()
            reusable_templates = connection.execute(
                "SELECT t.*, COUNT(p.id) AS usage_count FROM document_templates t "
                "LEFT JOIN offer_processes p ON p.selected_template_id=t.id "
                "WHERE t.owner=? GROUP BY t.id ORDER BY t.updated_at DESC, t.id DESC",
                (owner,),
            ).fetchall()
            internal_documents = connection.execute(
                "SELECT d.*, COUNT(pe.id) AS price_count FROM internal_documents d "
                "LEFT JOIN price_entries pe ON pe.internal_document_id=d.id WHERE d.owner=? "
                "GROUP BY d.id ORDER BY d.updated_at DESC, d.id DESC",
                (owner,),
            ).fetchall()
        return templates.TemplateResponse(request, "index.html", {"processes": processes, "owner": owner, "reusable_templates": reusable_templates, "internal_documents": internal_documents, "supported_placeholders": SUPPORTED_PLACEHOLDERS})

    @app.post("/processes")
    def create_process(
        customer: str = Form(min_length=1), project_name: str = Form(min_length=1), offer_number: str = Form(min_length=1),
        offer_deadline: str = Form(""), requested_delivery: str = Form(""), language: str = Form("de"), currency: str = Form("EUR"),
        x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None),
    ):
        owner = user(x_forwarded_user, x_user)
        if language not in {"de", "en", "fr"} or currency not in {"EUR", "CHF", "USD"}:
            raise HTTPException(422, "Ungültige Sprache oder Währung")
        stamp = now()
        with database.connect() as connection:
            cursor = connection.execute(
                "INSERT INTO offer_processes(owner, customer, project_name, offer_number, offer_deadline, requested_delivery, language, currency, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (owner, customer.strip(), project_name.strip(), offer_number.strip(), offer_deadline, requested_delivery, language, currency, stamp, stamp),
            )
            process_id = cursor.lastrowid
            database.audit(connection, process_id, owner, "Vorgang angelegt")
        return RedirectResponse(f"/processes/{process_id}", status_code=303)

    @app.post("/processes/{process_id}/delete")
    def delete_process(process_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        with database.connect() as connection:
            process = get_process(connection, process_id, owner)
            running = connection.execute(
                "SELECT 1 FROM jobs WHERE process_id=? AND status IN ('queued', 'running')",
                (process_id,),
            ).fetchone()
            if running:
                raise HTTPException(409, "Eine laufende Verarbeitung muss vor dem Löschen abgeschlossen sein")
            document_files = connection.execute("SELECT stored_name FROM documents WHERE process_id=?", (process_id,)).fetchall()
            export_files = connection.execute("SELECT stored_name FROM generated_artifacts WHERE process_id=?", (process_id,)).fetchall()
            connection.execute("DELETE FROM offer_processes WHERE id=? AND owner=?", (process_id, owner))
        for row in document_files:
            (settings.data_dir / "uploads" / row["stored_name"]).unlink(missing_ok=True)
        for row in export_files:
            (settings.data_dir / "exports" / row["stored_name"]).unlink(missing_ok=True)
        return RedirectResponse("/", status_code=303)

    @app.post("/internal-documents")
    async def upload_internal_document(
        document_type: str = Form("Referenzdokument"), file: UploadFile = File(...),
        x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None),
    ):
        owner = user(x_forwarded_user, x_user)
        if document_type not in {"Preisliste", "Referenzdokument"}:
            raise HTTPException(422, "Ungültiger interner Dokumenttyp")
        original_name = Path(file.filename or "datei").name
        suffix = Path(original_name).suffix.lower()
        if suffix not in ALLOWED_EXTENSIONS:
            raise HTTPException(415, "Nicht unterstützter Dateityp")
        content = await file.read(settings.max_upload_bytes + 1)
        if len(content) > settings.max_upload_bytes:
            raise HTTPException(413, "Datei ist zu groß")
        stored_name = f"{secrets.token_hex(16)}{suffix}"
        path = settings.data_dir / "internal" / stored_name
        path.write_bytes(content)
        stamp = now()
        try:
            extracted_text = extract_text(path)
            parsed_prices = parse_price_entries(extracted_text, original_name) if document_type == "Preisliste" else []
            status = f"extrahiert · {len(parsed_prices)} Preise" if document_type == "Preisliste" else "extrahiert"
        except Exception as exc:
            extracted_text = ""
            parsed_prices = []
            status = f"Fehler: {str(exc)[:180]}"
        with database.connect() as connection:
            document_id = connection.execute(
                "INSERT INTO internal_documents(owner, original_name, stored_name, media_type, document_type, sha256, extraction_status, extracted_text, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (owner, original_name, stored_name, file.content_type or mimetypes.guess_type(original_name)[0], document_type, hashlib.sha256(content).hexdigest(), status, extracted_text, stamp, stamp),
            ).lastrowid
            for entry in parsed_prices:
                connection.execute(
                    "INSERT INTO price_entries(internal_document_id, sku, description, unit_price, currency, unit, source_locator) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (document_id, entry["sku"], entry["description"], entry["unit_price"], entry["currency"], entry["unit"], entry["source_locator"]),
                )
        return RedirectResponse("/#internal-documents", status_code=303)

    @app.get("/internal-documents/{document_id}/download")
    def download_internal_document(document_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        with database.connect() as connection:
            document = connection.execute("SELECT * FROM internal_documents WHERE id=? AND owner=?", (document_id, owner)).fetchone()
        if not document:
            raise HTTPException(404, "Internes Dokument nicht gefunden")
        path = settings.data_dir / "internal" / document["stored_name"]
        if not path.is_file():
            raise HTTPException(410, "Interne Datei ist nicht mehr vorhanden")
        return FileResponse(path, filename=document["original_name"], media_type=document["media_type"] or "application/octet-stream")

    @app.post("/internal-documents/{document_id}/delete")
    def delete_internal_document(document_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        with database.connect() as connection:
            document = connection.execute("SELECT * FROM internal_documents WHERE id=? AND owner=?", (document_id, owner)).fetchone()
            if not document:
                raise HTTPException(404, "Internes Dokument nicht gefunden")
            connection.execute("DELETE FROM internal_documents WHERE id=?", (document_id,))
        (settings.data_dir / "internal" / document["stored_name"]).unlink(missing_ok=True)
        return RedirectResponse("/#internal-documents", status_code=303)

    @app.get("/processes/{process_id}", response_class=HTMLResponse)
    def detail(request: Request, process_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        with database.connect() as connection:
            process = get_process(connection, process_id, owner)
            documents = connection.execute("SELECT * FROM documents WHERE process_id=? ORDER BY id", (process_id,)).fetchall()
            requirements = connection.execute("SELECT * FROM requirements WHERE process_id=? ORDER BY category, id", (process_id,)).fetchall()
            artifacts = connection.execute("SELECT * FROM generated_artifacts WHERE process_id=? ORDER BY id DESC", (process_id,)).fetchall()
            reusable_templates = connection.execute("SELECT * FROM document_templates WHERE owner=? ORDER BY id DESC", (owner,)).fetchall()
            sections = connection.execute("SELECT * FROM draft_sections WHERE process_id=? ORDER BY sort_order", (process_id,)).fetchall()
            bom_items = connection.execute("SELECT * FROM bom_items WHERE process_id=? ORDER BY position, id", (process_id,)).fetchall()
            email_draft = connection.execute("SELECT * FROM email_drafts WHERE process_id=?", (process_id,)).fetchone()
            email_attachment_ids = set()
            if email_draft:
                email_attachment_ids = {row[0] for row in connection.execute("SELECT artifact_id FROM email_attachments WHERE email_draft_id=?", (email_draft["id"],)).fetchall()}
            last_job = connection.execute("SELECT * FROM jobs WHERE process_id=? ORDER BY id DESC LIMIT 1", (process_id,)).fetchone()
            internal_document_count = connection.execute("SELECT COUNT(*) FROM internal_documents WHERE owner=?", (owner,)).fetchone()[0]
            price_entry_count = connection.execute(
                "SELECT COUNT(*) FROM price_entries pe JOIN internal_documents d ON d.id=pe.internal_document_id WHERE d.owner=? AND pe.currency=?",
                (owner, process["currency"]),
            ).fetchone()[0]
        current_step = STATUS_ORDER.index(process["status"]) if process["status"] in STATUS_ORDER else 2
        return templates.TemplateResponse(request, "detail.html", {"process": process, "documents": documents, "requirements": requirements, "requirement_categories": REQUIREMENT_CATEGORIES, "artifacts": artifacts, "reusable_templates": reusable_templates, "sections": sections, "bom_items": bom_items, "email_draft": email_draft, "email_attachment_ids": email_attachment_ids, "smtp_configured": bool(settings.smtp_host), "last_job": last_job, "statuses": STATUS_ORDER, "current_step": current_step, "internal_document_count": internal_document_count, "price_entry_count": price_entry_count})

    @app.get("/processes/{process_id}/status")
    def status(process_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        with database.connect() as connection:
            process = get_process(connection, process_id, owner)
            job = connection.execute("SELECT status, error, result_mode, warning FROM jobs WHERE process_id=? ORDER BY id DESC LIMIT 1", (process_id,)).fetchone()
        return {"status": process["status"], "job": dict(job) if job else None}

    @app.post("/processes/{process_id}/documents")
    async def upload_document(process_id: int, file: UploadFile = File(...), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in ALLOWED_EXTENSIONS:
            raise HTTPException(415, "Nicht unterstützter Dateityp")
        content = await file.read(settings.max_upload_bytes + 1)
        if len(content) > settings.max_upload_bytes:
            raise HTTPException(413, "Datei ist zu groß")
        stored_name = f"{secrets.token_hex(16)}{suffix}"
        with database.connect() as connection:
            get_process(connection, process_id, owner)
            (settings.data_dir / "uploads" / stored_name).write_bytes(content)
            connection.execute(
                "INSERT INTO documents(process_id, original_name, stored_name, media_type, sha256, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (process_id, Path(file.filename or "datei").name, stored_name, file.content_type or mimetypes.guess_type(stored_name)[0], hashlib.sha256(content).hexdigest(), now()),
            )
            connection.execute("UPDATE offer_processes SET status='Dokumente hochladen', updated_at=? WHERE id=?", (now(), process_id))
            database.audit(connection, process_id, owner, "Dokument hochgeladen", Path(file.filename or "datei").name)
        return RedirectResponse(f"/processes/{process_id}", status_code=303)

    @app.post("/processes/{process_id}/documents/{document_id}/delete")
    def delete_document(process_id: int, document_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        with database.connect() as connection:
            get_process(connection, process_id, owner)
            document = connection.execute("SELECT * FROM documents WHERE id=? AND process_id=?", (document_id, process_id)).fetchone()
            if not document:
                raise HTTPException(404, "Dokument nicht gefunden")
            connection.execute("DELETE FROM documents WHERE id=?", (document_id,))
            database.audit(connection, process_id, owner, "Dokument gelöscht", document["original_name"])
        (settings.data_dir / "uploads" / document["stored_name"]).unlink(missing_ok=True)
        return RedirectResponse(f"/processes/{process_id}", status_code=303)

    @app.post("/processes/{process_id}/analyze")
    def analyze(process_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        with database.connect() as connection:
            get_process(connection, process_id, owner)
            count = connection.execute("SELECT COUNT(*) FROM documents WHERE process_id=?", (process_id,)).fetchone()[0]
            running = connection.execute("SELECT 1 FROM jobs WHERE process_id=? AND status IN ('queued','running')", (process_id,)).fetchone()
            if not count:
                raise HTTPException(409, "Bitte zuerst Dokumente hochladen")
            if not running:
                stamp = now()
                connection.execute("INSERT INTO jobs(process_id, job_type, status, created_at, updated_at) VALUES (?, 'analysis', 'queued', ?, ?)", (process_id, stamp, stamp))
                connection.execute("UPDATE offer_processes SET status='Analyse läuft', updated_at=? WHERE id=?", (stamp, process_id))
                database.audit(connection, process_id, owner, "Analyse gestartet")
        return RedirectResponse(f"/processes/{process_id}", status_code=303)

    @app.post("/processes/{process_id}/auto-process")
    def auto_process(process_id: int, template_id: str = Form(""), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        selected_template_id: int | None = None
        if template_id:
            try:
                selected_template_id = int(template_id)
            except ValueError as exc:
                raise HTTPException(422, "Ungültige Vorlagen-ID") from exc
        with database.connect() as connection:
            get_process(connection, process_id, owner)
            if selected_template_id is not None:
                get_document_template(connection, selected_template_id, owner)
            count = connection.execute("SELECT COUNT(*) FROM documents WHERE process_id=?", (process_id,)).fetchone()[0]
            running = connection.execute("SELECT 1 FROM jobs WHERE process_id=? AND status IN ('queued','running')", (process_id,)).fetchone()
            if not count:
                raise HTTPException(409, "Bitte zuerst Dokumente hochladen")
            if running:
                raise HTTPException(409, "Für diesen Vorgang läuft bereits eine Verarbeitung")
            stamp = now()
            connection.execute(
                "INSERT INTO jobs(process_id, job_type, status, template_id, created_at, updated_at) VALUES (?, 'full_process', 'queued', ?, ?, ?)",
                (process_id, selected_template_id, stamp, stamp),
            )
            connection.execute("UPDATE offer_processes SET status='Automatische Verarbeitung läuft', updated_at=? WHERE id=?", (stamp, process_id))
            database.audit(connection, process_id, owner, "Automatische Verarbeitung gestartet", "Prüfung und Freigabe werden übersprungen")
        return RedirectResponse(f"/processes/{process_id}", status_code=303)

    @app.post("/processes/{process_id}/requirements/{requirement_id}")
    def update_requirement(process_id: int, requirement_id: int, requirement_text: str = Form(min_length=1), category: str = Form(min_length=1), approved: bool = Form(False), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        if category not in REQUIREMENT_CATEGORIES:
            raise HTTPException(422, "Ungültige Anforderungskategorie")
        with database.connect() as connection:
            get_process(connection, process_id, owner)
            cursor = connection.execute("UPDATE requirements SET requirement_text=?, category=?, approved=?, updated_at=? WHERE id=? AND process_id=?", (requirement_text.strip(), category.strip(), int(approved), now(), requirement_id, process_id))
            if not cursor.rowcount:
                raise HTTPException(404, "Anforderung nicht gefunden")
            database.audit(connection, process_id, owner, "Anforderung bearbeitet", str(requirement_id))
        return RedirectResponse(f"/processes/{process_id}", status_code=303)

    @app.post("/processes/{process_id}/approve")
    def approve(process_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        with database.connect() as connection:
            process = get_process(connection, process_id, owner)
            count = connection.execute("SELECT COUNT(*) FROM requirements WHERE process_id=?", (process_id,)).fetchone()[0]
            if process["status"] != "Anforderungen zu prüfen" or not count:
                raise HTTPException(409, "Es liegen keine prüfbaren Anforderungen vor")
            connection.execute("UPDATE requirements SET approved=1, updated_at=? WHERE process_id=?", (now(), process_id))
            connection.execute("UPDATE offer_processes SET status='Anforderungen freigegeben', updated_at=? WHERE id=?", (now(), process_id))
            database.audit(connection, process_id, owner, "Anforderungen freigegeben", f"{count} Anforderungen")
        return RedirectResponse(f"/processes/{process_id}", status_code=303)

    @app.post("/templates")
    async def upload_template(display_name: str = Form(""), description: str = Form(""), file: UploadFile = File(...), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        if Path(file.filename or "").suffix.lower() != ".docx":
            raise HTTPException(415, "Vorlagen müssen DOCX-Dateien sein")
        content = await file.read(settings.max_upload_bytes + 1)
        if len(content) > settings.max_upload_bytes:
            raise HTTPException(413, "Vorlage ist zu groß")
        try:
            validate_docx(content)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        stored_name = f"{secrets.token_hex(16)}.docx"
        (settings.data_dir / "templates" / stored_name).write_bytes(content)
        stamp = now()
        name = display_name.strip()[:150] or Path(file.filename or "vorlage.docx").name
        with database.connect() as connection:
            connection.execute(
                "INSERT INTO document_templates(owner, name, description, stored_name, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (owner, name, description.strip()[:1000], stored_name, stamp, stamp),
            )
        return RedirectResponse("/#templates", status_code=303)

    @app.get("/templates/{template_id}", response_class=HTMLResponse)
    def template_detail(request: Request, template_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        with database.connect() as connection:
            template_row = get_document_template(connection, template_id, owner)
        path = settings.data_dir / "templates" / template_row["stored_name"]
        if not path.is_file():
            raise HTTPException(410, "Vorlagendatei ist nicht mehr vorhanden")
        try:
            preview = preview_docx(path)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return templates.TemplateResponse(request, "template_detail.html", {"template": template_row, "preview": preview})

    @app.get("/templates/{template_id}/download")
    def download_template(template_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        with database.connect() as connection:
            template_row = get_document_template(connection, template_id, owner)
        path = settings.data_dir / "templates" / template_row["stored_name"]
        if not path.is_file():
            raise HTTPException(410, "Vorlagendatei ist nicht mehr vorhanden")
        filename = template_row["name"] if template_row["name"].lower().endswith(".docx") else f"{template_row['name']}.docx"
        return FileResponse(path, filename=filename, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")

    @app.post("/templates/{template_id}/metadata")
    def update_template_metadata(template_id: int, display_name: str = Form(min_length=1), description: str = Form(""), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        with database.connect() as connection:
            get_document_template(connection, template_id, owner)
            connection.execute(
                "UPDATE document_templates SET name=?, description=?, updated_at=? WHERE id=?",
                (display_name.strip()[:150], description.strip()[:1000], now(), template_id),
            )
        return RedirectResponse(f"/templates/{template_id}", status_code=303)

    @app.post("/templates/{template_id}/replace")
    async def replace_template(template_id: int, file: UploadFile = File(...), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        if Path(file.filename or "").suffix.lower() != ".docx":
            raise HTTPException(415, "Vorlagen müssen DOCX-Dateien sein")
        content = await file.read(settings.max_upload_bytes + 1)
        if len(content) > settings.max_upload_bytes:
            raise HTTPException(413, "Vorlage ist zu groß")
        try:
            validate_docx(content)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        with database.connect() as connection:
            template_row = get_document_template(connection, template_id, owner)
        new_stored_name = f"{secrets.token_hex(16)}.docx"
        (settings.data_dir / "templates" / new_stored_name).write_bytes(content)
        with database.connect() as connection:
            connection.execute("UPDATE document_templates SET stored_name=?, updated_at=? WHERE id=?", (new_stored_name, now(), template_id))
        (settings.data_dir / "templates" / template_row["stored_name"]).unlink(missing_ok=True)
        return RedirectResponse(f"/templates/{template_id}", status_code=303)

    @app.post("/templates/{template_id}/delete")
    def delete_template(template_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        with database.connect() as connection:
            template_row = get_document_template(connection, template_id, owner)
            if template_row["usage_count"]:
                raise HTTPException(409, "Vorlage wird noch von einem Angebotsentwurf verwendet")
            connection.execute("DELETE FROM document_templates WHERE id=?", (template_id,))
        (settings.data_dir / "templates" / template_row["stored_name"]).unlink(missing_ok=True)
        return RedirectResponse("/#templates", status_code=303)

    @app.post("/processes/{process_id}/generate")
    def generate(process_id: int, template_id: str = Form(""), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        try:
            selected_template_id = int(template_id) if template_id else None
        except ValueError as exc:
            raise HTTPException(422, "Ungültige Vorlagen-ID") from exc
        generate_outputs(process_id, owner, selected_template_id)
        return RedirectResponse(f"/processes/{process_id}", status_code=303)

    @app.post("/processes/{process_id}/sections/{section_id}")
    def update_section(process_id: int, section_id: int, title: str = Form(min_length=1), content: str = Form(min_length=1), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        with database.connect() as connection:
            get_process(connection, process_id, owner)
            cursor = connection.execute("UPDATE draft_sections SET title=?, content=?, updated_at=? WHERE id=? AND process_id=?", (title.strip(), content.strip(), now(), section_id, process_id))
            if not cursor.rowcount:
                raise HTTPException(404, "Entwurfsabschnitt nicht gefunden")
            database.audit(connection, process_id, owner, "Entwurfstext bearbeitet", title.strip())
        render_exports(process_id)
        return RedirectResponse(f"/processes/{process_id}#drafts", status_code=303)

    @app.post("/processes/{process_id}/bom/{item_id}")
    def update_bom_item(process_id: int, item_id: int, position: int = Form(...), category: str = Form(min_length=1), description: str = Form(min_length=1), quantity: float = Form(gt=0), unit: str = Form(min_length=1), unit_price: str = Form(""), price_currency: str = Form("EUR"), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        parsed_price = parse_decimal(unit_price) if unit_price.strip() else None
        if unit_price.strip() and parsed_price is None:
            raise HTTPException(422, "Ungültiger Einzelpreis")
        if price_currency not in {"EUR", "CHF", "USD"}:
            raise HTTPException(422, "Ungültige Währung")
        with database.connect() as connection:
            get_process(connection, process_id, owner)
            cursor = connection.execute("UPDATE bom_items SET position=?, category=?, description=?, quantity=?, unit=?, unit_price=?, price_currency=?, price_source=CASE WHEN ? IS NULL THEN '' WHEN unit_price IS ? THEN price_source ELSE 'Manuell gepflegt' END, updated_at=? WHERE id=? AND process_id=?", (position, category.strip(), description.strip(), quantity, unit.strip(), parsed_price, price_currency, parsed_price, parsed_price, now(), item_id, process_id))
            if not cursor.rowcount:
                raise HTTPException(404, "Materialposition nicht gefunden")
            database.audit(connection, process_id, owner, "Materialposition bearbeitet", str(position))
        render_exports(process_id)
        return RedirectResponse(f"/processes/{process_id}#bom", status_code=303)

    @app.post("/processes/{process_id}/bom")
    def add_bom_item(process_id: int, description: str = Form(min_length=1), quantity: float = Form(gt=0), unit: str = Form(min_length=1), unit_price: str = Form(""), price_currency: str = Form("EUR"), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        parsed_price = parse_decimal(unit_price) if unit_price.strip() else None
        if unit_price.strip() and parsed_price is None:
            raise HTTPException(422, "Ungültiger Einzelpreis")
        if price_currency not in {"EUR", "CHF", "USD"}:
            raise HTTPException(422, "Ungültige Währung")
        with database.connect() as connection:
            get_process(connection, process_id, owner)
            position = connection.execute("SELECT COALESCE(MAX(position), 0) + 10 FROM bom_items WHERE process_id=?", (process_id,)).fetchone()[0]
            connection.execute("INSERT INTO bom_items(process_id, position, category, description, quantity, unit, unit_price, price_currency, price_source, updated_at) VALUES (?, ?, 'Manuell', ?, ?, ?, ?, ?, ?, ?)", (process_id, position, description.strip(), quantity, unit.strip(), parsed_price, price_currency, "Manuell gepflegt" if parsed_price is not None else "", now()))
            database.audit(connection, process_id, owner, "Materialposition ergänzt", str(position))
        render_exports(process_id)
        return RedirectResponse(f"/processes/{process_id}#bom", status_code=303)

    @app.post("/processes/{process_id}/bom/{item_id}/delete")
    def delete_bom_item(process_id: int, item_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        with database.connect() as connection:
            get_process(connection, process_id, owner)
            connection.execute("DELETE FROM bom_items WHERE id=? AND process_id=?", (item_id, process_id))
            database.audit(connection, process_id, owner, "Materialposition gelöscht", str(item_id))
        render_exports(process_id)
        return RedirectResponse(f"/processes/{process_id}#bom", status_code=303)

    @app.get("/processes/{process_id}/artifacts/{artifact_id}")
    def download(process_id: int, artifact_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        with database.connect() as connection:
            get_process(connection, process_id, owner)
            artifact = connection.execute("SELECT * FROM generated_artifacts WHERE id=? AND process_id=?", (artifact_id, process_id)).fetchone()
            if not artifact:
                raise HTTPException(404, "Export nicht gefunden")
        path = settings.data_dir / "exports" / artifact["stored_name"]
        if not path.is_file():
            raise HTTPException(404, "Exportdatei nicht gefunden")
        return FileResponse(path, filename=artifact["filename"], media_type="application/octet-stream")

    @app.post("/processes/{process_id}/email")
    def save_email_draft(process_id: int, recipient: str = Form(min_length=3), subject: str = Form(min_length=1), body: str = Form(min_length=1), attachment_ids: list[int] = Form(default=[]), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        address = parseaddr(recipient)[1]
        if "@" not in address:
            raise HTTPException(422, "Ungültige Empfängeradresse")
        with database.connect() as connection:
            get_process(connection, process_id, owner)
            allowed_rows = connection.execute("SELECT * FROM generated_artifacts WHERE process_id=? AND artifact_type != 'Materialvorschlag'", (process_id,)).fetchall()
            allowed_ids = {row["id"] for row in allowed_rows}
            if any(artifact_id not in allowed_ids for artifact_id in attachment_ids):
                raise HTTPException(422, "XLSX- oder fremde Anhänge sind für Kunden-E-Mails nicht zulässig")
            stamp = now()
            connection.execute(
                "INSERT INTO email_drafts(process_id, recipient, subject, body, status, created_at, updated_at) VALUES (?, ?, ?, ?, 'Entwurf', ?, ?) ON CONFLICT(process_id) DO UPDATE SET recipient=excluded.recipient, subject=excluded.subject, body=excluded.body, status='Entwurf', sent_at=NULL, updated_at=excluded.updated_at",
                (process_id, address, subject.strip(), body.strip(), stamp, stamp),
            )
            draft_id = connection.execute("SELECT id FROM email_drafts WHERE process_id=?", (process_id,)).fetchone()[0]
            connection.execute("DELETE FROM email_attachments WHERE email_draft_id=?", (draft_id,))
            for artifact_id in set(attachment_ids):
                connection.execute("INSERT INTO email_attachments(email_draft_id, artifact_id) VALUES (?, ?)", (draft_id, artifact_id))
            database.audit(connection, process_id, owner, "Kunden-E-Mail vorbereitet", address)
        return RedirectResponse(f"/processes/{process_id}#email", status_code=303)

    @app.post("/processes/{process_id}/email/send")
    def send_email(process_id: int, confirm: bool = Form(False), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = user(x_forwarded_user, x_user)
        if not confirm:
            raise HTTPException(409, "Der Versand muss ausdrücklich bestätigt werden")
        if not settings.smtp_host:
            raise HTTPException(409, "SMTP ist nicht konfiguriert; der Entwurf wurde nicht versendet")
        with database.connect() as connection:
            get_process(connection, process_id, owner)
            draft = connection.execute("SELECT * FROM email_drafts WHERE process_id=?", (process_id,)).fetchone()
            if not draft:
                raise HTTPException(409, "Bitte zuerst einen E-Mail-Entwurf speichern")
            attachments = connection.execute(
                "SELECT a.* FROM generated_artifacts a JOIN email_attachments ea ON ea.artifact_id=a.id WHERE ea.email_draft_id=? AND a.process_id=? AND a.artifact_type != 'Materialvorschlag'",
                (draft["id"], process_id),
            ).fetchall()
        message = EmailMessage()
        message["From"] = settings.smtp_from
        message["To"] = draft["recipient"]
        message["Subject"] = draft["subject"]
        message.set_content(draft["body"])
        for artifact in attachments:
            path = settings.data_dir / "exports" / artifact["stored_name"]
            message.add_attachment(path.read_bytes(), maintype="application", subtype="vnd.openxmlformats-officedocument.wordprocessingml.document", filename=artifact["filename"])
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
                smtp.ehlo()
                if settings.smtp_starttls:
                    smtp.starttls()
                    smtp.ehlo()
                if settings.smtp_username:
                    smtp.login(settings.smtp_username, settings.smtp_password)
                smtp.send_message(message)
        except (OSError, smtplib.SMTPException) as exc:
            raise HTTPException(502, f"E-Mail-Versand fehlgeschlagen: {exc}") from exc
        with database.connect() as connection:
            connection.execute("UPDATE email_drafts SET status='Versendet', sent_at=?, updated_at=? WHERE id=?", (now(), now(), draft["id"]))
            database.audit(connection, process_id, owner, "Kunden-E-Mail versendet", draft["recipient"])
        return RedirectResponse(f"/processes/{process_id}#email", status_code=303)

    return app


app = create_app()
