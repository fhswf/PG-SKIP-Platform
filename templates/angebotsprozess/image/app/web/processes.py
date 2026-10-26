"""Process overview, customer documents and requirement review endpoints."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import urlencode
import hashlib
import mimetypes
import secrets

from fastapi import Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse

from ..intelligence.analysis import REQUIREMENT_CATEGORIES
from ..calculation.selection import calculation_context
from ..db import now
from ..documents.extraction import ALLOWED_EXTENSIONS
from ..intelligence.workflow import explanation_state
from ..intelligence.technical import build_inputs, get_description

STATUS_ORDER = ["Angelegt", "Dokumente hochladen", "Analyse läuft", "Anforderungen zu prüfen", "Anforderungen freigegeben", "Entwurf erstellt"]


def register_routes(app, context):
    settings = context.settings
    database = context.database
    templates = context.templates
    user = context.user
    get_process = context.get_process
    get_document_template = context.get_document_template

    def processing_running(connection, process_id):
        return connection.execute("SELECT 1 FROM jobs WHERE process_id=? AND status IN ('queued','running')", (process_id,)).fetchone()

    def queue_processing(connection, process_id, owner, action, details="", *, job_type="full_process", template_id=None):
        stamp = now()
        connection.execute(
            "INSERT INTO jobs(process_id, job_type, status, template_id, created_at, updated_at) VALUES (?, ?, 'queued', ?, ?, ?)",
            (process_id, job_type, template_id, stamp, stamp),
        )
        status = "Analyse läuft" if job_type == "analysis" else "Automatische Verarbeitung läuft"
        connection.execute("UPDATE offer_processes SET status=?, updated_at=? WHERE id=?", (status, stamp, process_id))
        database.audit(connection, process_id, owner, action, details)

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request, owner: str = Depends(user)):
        with database.connect() as connection:
            processes = connection.execute("SELECT * FROM offer_processes WHERE owner=? ORDER BY updated_at DESC", (owner,)).fetchall()
        return templates.TemplateResponse(request, "index.html", {"processes": processes, "owner": owner})

    @app.post("/processes")
    def create_process(
        customer: str = Form(min_length=1), project_name: str = Form(min_length=1), offer_number: str = Form(min_length=1),
        offer_deadline: str = Form(""), requested_delivery: str = Form(""), language: str = Form("de"), currency: str = Form("EUR"),
        owner: str = Depends(user),
    ):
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
    def delete_process(process_id: int, owner: str = Depends(user)):
        with database.connect() as connection:
            process = get_process(connection, process_id, owner)
            if processing_running(connection, process_id):
                raise HTTPException(409, "Eine laufende Verarbeitung muss vor dem Löschen abgeschlossen sein")
            document_files = connection.execute("SELECT stored_name FROM documents WHERE process_id=?", (process_id,)).fetchall()
            export_files = connection.execute("SELECT stored_name FROM generated_artifacts WHERE process_id=?", (process_id,)).fetchall()
            connection.execute("DELETE FROM offer_processes WHERE id=? AND owner=?", (process_id, owner))
        for row in document_files:
            (settings.data_dir / "uploads" / row["stored_name"]).unlink(missing_ok=True)
        for row in export_files:
            (settings.data_dir / "exports" / row["stored_name"]).unlink(missing_ok=True)
        return RedirectResponse("/", status_code=303)

    @app.get("/processes/{process_id}", response_class=HTMLResponse)
    def detail(request: Request, process_id: int, owner: str = Depends(user)):
        with database.connect() as connection:
            process = get_process(connection, process_id, owner)
            documents = connection.execute("SELECT * FROM documents WHERE process_id=? ORDER BY id", (process_id,)).fetchall()
            requirements = connection.execute("SELECT * FROM requirements WHERE process_id=? ORDER BY category, id", (process_id,)).fetchall()
            artifacts = connection.execute("SELECT * FROM generated_artifacts WHERE process_id=? ORDER BY id DESC", (process_id,)).fetchall()
            reusable_templates = connection.execute("SELECT * FROM document_templates WHERE owner=? ORDER BY id DESC", (owner,)).fetchall()
            sections = connection.execute("SELECT * FROM draft_sections WHERE process_id=? ORDER BY sort_order", (process_id,)).fetchall()
            email_draft = connection.execute("SELECT * FROM email_drafts WHERE process_id=?", (process_id,)).fetchone()
            email_attachment_ids = set()
            if email_draft:
                email_attachment_ids = {row[0] for row in connection.execute("SELECT artifact_id FROM email_attachments WHERE email_draft_id=?", (email_draft["id"],)).fetchall()}
            last_job = connection.execute("SELECT * FROM jobs WHERE process_id=? AND job_type!='price_explanation' ORDER BY id DESC LIMIT 1", (process_id,)).fetchone()
            calculation_data = calculation_context(connection, process_id, owner, process['currency'])
            calculation_data['structured_error'] = request.query_params.get('calculation_error', '')[:2000]
            calculation_data.update(explanation_state(connection, process_id, calculation_data))
            technical_inputs = build_inputs(dict(process), {row['section_type']: dict(row) for row in sections},
                                           calculation_data['calculation_bom'],
                                           calculation_data['solution_plans'])
            calculation_data['technical_description'] = get_description(connection, process_id, technical_inputs)
            calculation_data['technical_llm_available'] = settings.litellm_enabled and bool(settings.litellm_api_key)
            calculation_data['processing_error'] = request.query_params.get('processing_error', '')[:1000]
            calculation_data['document_names'] = {row['id']: row['original_name'] for row in documents}
        current_step = STATUS_ORDER.index(process["status"]) if process["status"] in STATUS_ORDER else 2
        return templates.TemplateResponse(request, "detail.html", {"process": process, "documents": documents, "requirements": requirements, "requirement_categories": REQUIREMENT_CATEGORIES, "artifacts": artifacts, "reusable_templates": reusable_templates, "sections": sections, "email_draft": email_draft, "email_attachment_ids": email_attachment_ids, "smtp_configured": bool(settings.smtp_host), "last_job": last_job, "statuses": STATUS_ORDER, "current_step": current_step, **calculation_data})

    @app.get("/processes/{process_id}/status")
    def status(process_id: int, owner: str = Depends(user)):
        with database.connect() as connection:
            # Keep process and job state in one snapshot when a worker finishes.
            connection.execute("BEGIN")
            process = get_process(connection, process_id, owner)
            job = connection.execute("SELECT status, error, result_mode, warning FROM jobs WHERE process_id=? AND job_type!='price_explanation' ORDER BY id DESC LIMIT 1", (process_id,)).fetchone()
            explaining = bool(connection.execute("SELECT 1 FROM jobs WHERE process_id=? AND job_type='price_explanation' AND status IN ('queued','running')", (process_id,)).fetchone())
        return {"status": process["status"], "job": dict(job) if job else None, "price_explanation_pending": explaining}

    @app.post("/processes/{process_id}/documents")
    async def upload_document(process_id: int, file: UploadFile = File(...), owner: str = Depends(user)):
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
    def delete_document(process_id: int, document_id: int, owner: str = Depends(user)):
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
    def analyze(process_id: int, owner: str = Depends(user)):
        with database.connect() as connection:
            get_process(connection, process_id, owner)
            count = connection.execute("SELECT COUNT(*) FROM documents WHERE process_id=?", (process_id,)).fetchone()[0]
            running = processing_running(connection, process_id)
            if not count:
                raise HTTPException(409, "Bitte zuerst Dokumente hochladen")
            if not running:
                queue_processing(connection, process_id, owner, "Analyse gestartet", job_type="analysis")
        return RedirectResponse(f"/processes/{process_id}", status_code=303)

    @app.post("/processes/{process_id}/auto-process")
    def auto_process(process_id: int, template_id: str = Form(""), owner: str = Depends(user)):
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
            running = processing_running(connection, process_id)
            if not count:
                raise HTTPException(409, "Bitte zuerst Dokumente hochladen")
            if running:
                raise HTTPException(409, "Für diesen Vorgang läuft bereits eine Verarbeitung")
            queue_processing(connection, process_id, owner, "Automatische Verarbeitung gestartet",
                             "Prüfung und Freigabe werden übersprungen", template_id=selected_template_id)
        return RedirectResponse(f"/processes/{process_id}", status_code=303)

    @app.post('/processes/{process_id}/upload-documents')
    async def upload_documents(process_id: int, files: list[UploadFile] | None = File(None),
                               owner: str = Depends(user)):
        with database.connect() as connection:
            get_process(connection, process_id, owner)
        written = []
        try:
            uploaded = [file for file in (files or []) if file.filename]
            if not uploaded:
                raise ValueError('Bitte mindestens eine Datei zum Hochladen auswählen.')
            if len(uploaded) > 10:
                raise ValueError('Höchstens zehn neue Dateien gemeinsam auswählen.')
            prepared = []
            total = 0
            for file in uploaded:
                filename = Path(file.filename.replace('\\', '/')).name
                suffix = Path(filename).suffix.lower()
                if suffix not in ALLOWED_EXTENSIONS:
                    raise ValueError(f'{filename}: Nicht unterstützter Dateityp.')
                content = await file.read(settings.max_upload_bytes + 1)
                total += len(content)
                if len(content) > settings.max_upload_bytes or total > 50 * 1024 * 1024:
                    raise ValueError('Die Dateigröße überschreitet die erlaubte Uploadgröße.')
                prepared.append((filename, suffix, content, file.content_type))
            with database.connect() as connection:
                connection.execute('BEGIN IMMEDIATE')
                get_process(connection, process_id, owner)
                if processing_running(connection, process_id):
                    raise ValueError('Die laufende Verarbeitung zuerst abwarten.')
                for filename, suffix, content, media_type in prepared:
                    checksum = hashlib.sha256(content).hexdigest()
                    if connection.execute('SELECT 1 FROM documents WHERE process_id=? AND sha256=?', (process_id, checksum)).fetchone():
                        continue
                    stored_name = secrets.token_hex(16) + suffix
                    path = settings.data_dir / 'uploads' / stored_name
                    written.append(path)
                    path.write_bytes(content)
                    connection.execute('INSERT INTO documents(process_id,original_name,stored_name,media_type,sha256,created_at) VALUES(?,?,?,?,?,?)',
                                       (process_id, filename, stored_name, media_type or mimetypes.guess_type(filename)[0], checksum, now()))
                if written:
                    connection.execute("UPDATE offer_processes SET status='Dokumente hochladen',updated_at=? WHERE id=?", (now(), process_id))
                    database.audit(connection, process_id, owner, 'Dokumente hochgeladen', f'{len(written)} neue Datei(en)')
        except Exception as exc:
            for path in written:
                path.unlink(missing_ok=True)
            if not isinstance(exc, ValueError):
                raise
            query = urlencode({'processing_error': str(exc)})
            return RedirectResponse(f'/processes/{process_id}?{query}#documents', status_code=303)
        return RedirectResponse(f'/processes/{process_id}#documents', status_code=303)

    @app.post('/processes/{process_id}/process-documents')
    async def process_documents(process_id: int, request: Request, template_id: str = Form(''),
                                owner: str = Depends(user)):
        form = await request.form()
        try:
            with database.connect() as connection:
                connection.execute('BEGIN IMMEDIATE')
                get_process(connection, process_id, owner)
                if any(getattr(value, 'filename', '') for _, value in form.multi_items()):
                    raise ValueError('Bitte neue Dateien zuerst über Hochladen speichern und anschließend alle Dokumente verarbeiten.')
                try:
                    selected_template = int(template_id) if template_id else None
                except ValueError:
                    raise ValueError('Eine gültige Angebotsvorlage auswählen.')
                if processing_running(connection, process_id):
                    raise ValueError('Die laufende Verarbeitung zuerst abwarten.')
                if selected_template is not None:
                    get_document_template(connection, selected_template, owner)
                if not connection.execute('SELECT 1 FROM documents WHERE process_id=?', (process_id,)).fetchone():
                    raise ValueError('Bitte zuerst alle Kundendokumente hochladen.')
                queue_processing(connection, process_id, owner, 'Dokumentverarbeitung gestartet',
                                 'Alle hochgeladenen Unterlagen, Kalkulation, Preiserklärung und Angebotsentwurf', template_id=selected_template)
        except ValueError as exc:
            query = urlencode({'processing_error': str(exc)})
            return RedirectResponse(f'/processes/{process_id}?{query}#documents', status_code=303)
        return RedirectResponse(f'/processes/{process_id}#calculation', status_code=303)

    @app.post("/processes/{process_id}/requirements/{requirement_id}")
    def update_requirement(process_id: int, requirement_id: int, requirement_text: str = Form(min_length=1), category: str = Form(min_length=1), approved: bool = Form(False), kind: str = Form(''), owner: str = Depends(user)):
        if category not in REQUIREMENT_CATEGORIES:
            raise HTTPException(422, "Ungültige Anforderungskategorie")
        if kind and kind not in {'Anforderung', 'Option', 'Klärungspunkt'}:
            raise HTTPException(422, 'Ungültiger Anforderungstyp')
        with database.connect() as connection:
            get_process(connection, process_id, owner)
            cursor = connection.execute("UPDATE requirements SET requirement_text=?, category=?, approved=?, kind=CASE WHEN ?='' THEN kind ELSE ? END, updated_at=? WHERE id=? AND process_id=?", (requirement_text.strip(), category.strip(), int(approved), kind, kind, now(), requirement_id, process_id))
            if not cursor.rowcount:
                raise HTTPException(404, "Anforderung nicht gefunden")
            database.audit(connection, process_id, owner, "Anforderung bearbeitet", str(requirement_id))
        return RedirectResponse(f"/processes/{process_id}", status_code=303)

    @app.post("/processes/{process_id}/approve")
    def approve(process_id: int, owner: str = Depends(user)):
        with database.connect() as connection:
            process = get_process(connection, process_id, owner)
            count = connection.execute("SELECT COUNT(*) FROM requirements WHERE process_id=?", (process_id,)).fetchone()[0]
            if process["status"] != "Anforderungen zu prüfen" or not count:
                raise HTTPException(409, "Es liegen keine prüfbaren Anforderungen vor")
            connection.execute("UPDATE requirements SET approved=1, updated_at=? WHERE process_id=?", (now(), process_id))
            connection.execute("UPDATE offer_processes SET status='Anforderungen freigegeben', updated_at=? WHERE id=?", (now(), process_id))
            database.audit(connection, process_id, owner, "Anforderungen freigegeben", f"{count} Anforderungen")
        return RedirectResponse(f"/processes/{process_id}", status_code=303)
