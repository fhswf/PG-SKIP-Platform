from __future__ import annotations

from contextlib import asynccontextmanager
from email.message import EmailMessage
from pathlib import Path
import hashlib
import json
import mimetypes
import secrets
import smtplib
import sqlite3

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .config import Settings, load_settings
from .db import Database, now
from .extraction import ALLOWED_EXTENSIONS, extract_text
from .intelligence import CATEGORIES, PRIORITIES, analyze, parse_inventory


BASE_DIR = Path(__file__).parent
STATUS_ORDER = ("Erfasst", "Analysiert", "Antwortentwurf", "Freigegeben", "Aktion erstellt", "Gelöst")
ACTION_TYPES = ("E-Mail-Antwort", "Wartungsauftrag", "Support-Ticket")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    database = Database(settings.database_path)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        (settings.data_dir / "knowledge").mkdir(parents=True, exist_ok=True)
        (settings.data_dir / "inventory").mkdir(parents=True, exist_ok=True)
        database.initialize()
        yield

    app = FastAPI(title="SKIP Serviceanfrage", lifespan=lifespan)
    app.state.database = database
    app.state.settings = settings
    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
    templates = Jinja2Templates(directory=BASE_DIR / "templates")

    def current_user(x_forwarded_user: str | None, x_user: str | None) -> str:
        return (x_forwarded_user or x_user or settings.default_user).strip().lower()

    def get_service_request(connection: sqlite3.Connection, request_id: int, owner: str) -> sqlite3.Row:
        row = connection.execute("SELECT * FROM service_requests WHERE id=? AND owner=?", (request_id, owner)).fetchone()
        if not row:
            raise HTTPException(404, "Serviceanfrage nicht gefunden")
        return row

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
            connection.execute("SELECT 1")
        return {"status": "ready"}

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            requests = connection.execute("SELECT * FROM service_requests WHERE owner=? ORDER BY updated_at DESC", (owner,)).fetchall()
            documents = connection.execute("SELECT * FROM knowledge_documents WHERE owner=? ORDER BY id DESC", (owner,)).fetchall()
            inventory = connection.execute("SELECT * FROM inventory_items WHERE owner=? ORDER BY sku", (owner,)).fetchall()
        return templates.TemplateResponse(request, "index.html", {"owner": owner, "requests": requests, "documents": documents, "inventory": inventory})

    @app.post("/requests")
    def create_request(
        customer_name: str = Form(min_length=1), customer_email: str = Form(min_length=3), subject: str = Form(min_length=1), request_text: str = Form(min_length=5),
        x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None),
    ):
        owner = current_user(x_forwarded_user, x_user)
        if "@" not in customer_email:
            raise HTTPException(422, "Ungültige Kunden-E-Mail-Adresse")
        stamp = now()
        with database.connect() as connection:
            cursor = connection.execute(
                "INSERT INTO service_requests(owner, customer_name, customer_email, subject, request_text, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (owner, customer_name.strip(), customer_email.strip(), subject.strip(), request_text.strip(), stamp, stamp),
            )
            request_id = cursor.lastrowid
            database.audit(connection, request_id, owner, "Serviceanfrage erfasst")
        return RedirectResponse(f"/requests/{request_id}", status_code=303)

    @app.get("/requests/{request_id}", response_class=HTMLResponse)
    def detail(request: Request, request_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            item = get_service_request(connection, request_id, owner)
            matches = connection.execute(
                "SELECT m.*, d.original_name FROM rag_matches m JOIN knowledge_documents d ON d.id=m.knowledge_document_id WHERE m.service_request_id=? ORDER BY m.score DESC",
                (request_id,),
            ).fetchall()
            actions = connection.execute("SELECT * FROM service_actions WHERE service_request_id=? ORDER BY id DESC", (request_id,)).fetchall()
            audits = connection.execute("SELECT * FROM audit_events WHERE service_request_id=? ORDER BY id DESC", (request_id,)).fetchall()
        action_views = [{**dict(action), "data": json.loads(action["payload"])} for action in actions]
        step = STATUS_ORDER.index(item["status"]) if item["status"] in STATUS_ORDER else 0
        recommended_action = "E-Mail-Antwort" if item["direct_solution"] else ("Wartungsauftrag" if item["category"] == "Wartung" else "Support-Ticket")
        return templates.TemplateResponse(request, "detail.html", {"item": item, "matches": matches, "actions": action_views, "audits": audits, "statuses": STATUS_ORDER, "step": step, "categories": CATEGORIES, "priorities": PRIORITIES, "action_types": ACTION_TYPES, "recommended_action": recommended_action, "smtp_configured": bool(settings.smtp_host)})

    @app.post("/requests/{request_id}/analyze")
    def analyze_request(request_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            item = get_service_request(connection, request_id, owner)
            documents = [dict(row) for row in connection.execute("SELECT * FROM knowledge_documents WHERE owner=?", (owner,)).fetchall()]
            inventory = [dict(row) for row in connection.execute("SELECT * FROM inventory_items WHERE owner=?", (owner,)).fetchall()]
        result, context, inventory_status, inventory_detail = analyze(settings, item["customer_name"], item["subject"], item["request_text"], documents, inventory)
        stamp = now()
        with database.connect() as connection:
            get_service_request(connection, request_id, owner)
            connection.execute("DELETE FROM rag_matches WHERE service_request_id=?", (request_id,))
            for match in context:
                connection.execute(
                    "INSERT INTO rag_matches(service_request_id, knowledge_document_id, score, excerpt) VALUES (?, ?, ?, ?)",
                    (request_id, match["document_id"], match["score"], match["excerpt"]),
                )
            connection.execute(
                "UPDATE service_requests SET category=?, priority=?, spare_part_ref=?, inventory_status=?, inventory_detail=?, response_text=?, analysis_mode=?, analysis_warning=?, direct_solution=?, status='Antwortentwurf', updated_at=? WHERE id=?",
                (result.category, result.priority, result.spare_part_ref, inventory_status, inventory_detail, result.response_text, result.mode, result.warning, int(result.direct_solution), stamp, request_id),
            )
            database.audit(connection, request_id, owner, "Anfrage analysiert", f"{result.category} · {result.priority} · {result.mode}")
        return RedirectResponse(f"/requests/{request_id}#review", status_code=303)

    @app.post("/requests/{request_id}/review")
    def save_review(
        request_id: int, category: str = Form(...), priority: str = Form(...), response_text: str = Form(min_length=5), direct_solution: bool = Form(False),
        x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None),
    ):
        owner = current_user(x_forwarded_user, x_user)
        if category not in CATEGORIES or priority not in PRIORITIES:
            raise HTTPException(422, "Ungültige Kategorie oder Priorität")
        with database.connect() as connection:
            get_service_request(connection, request_id, owner)
            connection.execute("UPDATE service_requests SET category=?, priority=?, response_text=?, direct_solution=?, status='Antwortentwurf', updated_at=? WHERE id=?", (category, priority, response_text.strip(), int(direct_solution), now(), request_id))
            database.audit(connection, request_id, owner, "Antwortentwurf bearbeitet")
        return RedirectResponse(f"/requests/{request_id}#review", status_code=303)

    @app.post("/requests/{request_id}/approve")
    def approve(request_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            item = get_service_request(connection, request_id, owner)
            if not item["response_text"] or not item["category"] or not item["priority"]:
                raise HTTPException(409, "Bitte Anfrage zuerst analysieren und Antwort prüfen")
            connection.execute("UPDATE service_requests SET status='Freigegeben', updated_at=? WHERE id=?", (now(), request_id))
            database.audit(connection, request_id, owner, "Antwort freigegeben")
        return RedirectResponse(f"/requests/{request_id}#actions", status_code=303)

    @app.post("/requests/{request_id}/actions")
    def create_action(request_id: int, action_type: str = Form(...), internal_note: str = Form(""), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        if action_type not in ACTION_TYPES:
            raise HTTPException(422, "Ungültige Folgeaktion")
        with database.connect() as connection:
            item = get_service_request(connection, request_id, owner)
            if item["status"] not in {"Freigegeben", "Aktion erstellt"}:
                raise HTTPException(409, "Antwort muss vor einer Folgeaktion freigegeben werden")
            payload = {
                "customer": item["customer_name"], "recipient": item["customer_email"], "subject": f"AW: {item['subject']}",
                "body": item["response_text"], "category": item["category"], "priority": item["priority"],
                "spare_part_ref": item["spare_part_ref"] or "", "inventory_status": item["inventory_status"] or "", "internal_note": internal_note.strip(),
            }
            action_id = connection.execute(
                "INSERT INTO service_actions(service_request_id, action_type, status, payload, created_at) VALUES (?, ?, 'Entwurf', ?, ?)",
                (request_id, action_type, json.dumps(payload, ensure_ascii=False), now()),
            ).lastrowid
            connection.execute("UPDATE service_requests SET status='Aktion erstellt', updated_at=? WHERE id=?", (now(), request_id))
            database.audit(connection, request_id, owner, f"{action_type} erstellt", f"Aktion {action_id}")
        return RedirectResponse(f"/requests/{request_id}#actions", status_code=303)

    @app.post("/requests/{request_id}/resolve")
    def resolve_request(
        request_id: int, response_text: str = Form(min_length=5), confirm: bool = Form(False),
        x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None),
    ):
        owner = current_user(x_forwarded_user, x_user)
        if not confirm:
            raise HTTPException(409, "Die Ticketlösung muss ausdrücklich fachlich bestätigt werden")
        with database.connect() as connection:
            item = get_service_request(connection, request_id, owner)
            if item["status"] not in {"Freigegeben", "Aktion erstellt", "Gelöst"}:
                raise HTTPException(409, "Die Antwort muss vor dem Lösen freigegeben werden")
            final_text = response_text.strip()
            payload = {
                "customer": item["customer_name"], "recipient": item["customer_email"], "subject": f"AW: {item['subject']}",
                "body": final_text, "category": item["category"], "priority": item["priority"],
                "spare_part_ref": item["spare_part_ref"] or "", "inventory_status": item["inventory_status"] or "",
                "internal_note": "Ticketlösung", "resolution": True,
            }
            action_id = connection.execute(
                "INSERT INTO service_actions(service_request_id, action_type, status, payload, created_at) VALUES (?, 'E-Mail-Antwort', 'Versandbereit', ?, ?)",
                (request_id, json.dumps(payload, ensure_ascii=False), now()),
            ).lastrowid
            resolved_at = now()
            connection.execute(
                "UPDATE service_requests SET response_text=?, status='Gelöst', resolved_at=?, resolution_sent_at=NULL, updated_at=? WHERE id=?",
                (final_text, resolved_at, resolved_at, request_id),
            )
            database.audit(connection, request_id, owner, "Ticket fachlich gelöst", f"E-Mail-Entwurf {action_id} versandbereit")
        return RedirectResponse(f"/requests/{request_id}#resolution", status_code=303)

    @app.post("/requests/{request_id}/actions/{action_id}/send")
    def send_resolution(
        request_id: int, action_id: int, confirm_send: bool = Form(False),
        x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None),
    ):
        owner = current_user(x_forwarded_user, x_user)
        if not confirm_send:
            raise HTTPException(409, "Der E-Mail-Versand muss ausdrücklich bestätigt werden")
        if not settings.smtp_host:
            raise HTTPException(409, "SMTP ist nicht konfiguriert; der Entwurf wurde nicht versendet")
        with database.connect() as connection:
            item = get_service_request(connection, request_id, owner)
            action = connection.execute("SELECT * FROM service_actions WHERE id=? AND service_request_id=?", (action_id, request_id)).fetchone()
        if not action or action["action_type"] != "E-Mail-Antwort":
            raise HTTPException(404, "E-Mail-Entwurf nicht gefunden")
        payload = json.loads(action["payload"])
        if not payload.get("resolution"):
            raise HTTPException(409, "Nur ein bestätigter Ticketlösungsentwurf kann über diesen Schritt versendet werden")
        if action["status"] == "Versendet":
            raise HTTPException(409, "Diese Ticketlösung wurde bereits versendet")
        message = EmailMessage()
        message["From"] = settings.smtp_from
        message["To"] = payload["recipient"]
        message["Subject"] = payload["subject"]
        message.set_content(payload["body"])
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
        sent_at = now()
        with database.connect() as connection:
            get_service_request(connection, request_id, owner)
            connection.execute("UPDATE service_actions SET status='Versendet' WHERE id=?", (action_id,))
            connection.execute("UPDATE service_requests SET resolution_sent_at=?, updated_at=? WHERE id=?", (sent_at, sent_at, request_id))
            database.audit(connection, request_id, owner, "Ticketlösung versendet", payload["recipient"])
        return RedirectResponse(f"/requests/{request_id}#resolution", status_code=303)

    @app.get("/requests/{request_id}/actions/{action_id}/download")
    def download_action(request_id: int, action_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            get_service_request(connection, request_id, owner)
            action = connection.execute("SELECT * FROM service_actions WHERE id=? AND service_request_id=?", (action_id, request_id)).fetchone()
        if not action:
            raise HTTPException(404, "Folgeaktion nicht gefunden")
        payload = json.loads(action["payload"])
        if action["action_type"] == "E-Mail-Antwort":
            message = EmailMessage()
            message["To"] = payload["recipient"]
            message["Subject"] = payload["subject"]
            message.set_content(payload["body"])
            return Response(message.as_bytes(), media_type="message/rfc822", headers={"Content-Disposition": f'attachment; filename="serviceantwort-{request_id}.eml"'})
        content = "\n".join((f"Typ: {action['action_type']}", f"Status: {action['status']}", f"Kategorie: {payload['category']}", f"Priorität: {payload['priority']}", f"Kunde: {payload['customer']}", f"Betreff: {payload['subject']}", f"Ersatzteil: {payload['spare_part_ref'] or '-'}", f"Bestand: {payload['inventory_status'] or '-'}", f"Interne Notiz: {payload['internal_note'] or '-'}", "", payload["body"]))
        return Response(content, media_type="text/plain; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="serviceaktion-{request_id}-{action_id}.txt"'})

    @app.post("/requests/{request_id}/delete")
    def delete_request(request_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            get_service_request(connection, request_id, owner)
            connection.execute("DELETE FROM service_requests WHERE id=? AND owner=?", (request_id, owner))
        return RedirectResponse("/", status_code=303)

    @app.post("/knowledge")
    async def upload_knowledge(file: UploadFile = File(...), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        original_name = Path(file.filename or "dokument").name
        suffix = Path(original_name).suffix.lower()
        if suffix not in ALLOWED_EXTENSIONS:
            raise HTTPException(415, "Nicht unterstützter Dateityp")
        content = await file.read(settings.max_upload_bytes + 1)
        if len(content) > settings.max_upload_bytes:
            raise HTTPException(413, "Datei ist zu groß")
        stored_name = f"{secrets.token_hex(16)}{suffix}"
        path = settings.data_dir / "knowledge" / stored_name
        path.write_bytes(content)
        try:
            text = extract_text(path)
            status = "extrahiert"
        except Exception as exc:
            text, status = "", f"Fehler: {str(exc)[:180]}"
        with database.connect() as connection:
            connection.execute(
                "INSERT INTO knowledge_documents(owner, original_name, stored_name, media_type, sha256, extracted_text, extraction_status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (owner, original_name, stored_name, file.content_type or mimetypes.guess_type(original_name)[0], hashlib.sha256(content).hexdigest(), text, status, now()),
            )
        return RedirectResponse("/#knowledge", status_code=303)

    @app.get("/knowledge/{document_id}/download")
    def download_knowledge(document_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            document = connection.execute("SELECT * FROM knowledge_documents WHERE id=? AND owner=?", (document_id, owner)).fetchone()
        if not document:
            raise HTTPException(404, "Wissensdokument nicht gefunden")
        path = settings.data_dir / "knowledge" / document["stored_name"]
        if not path.is_file():
            raise HTTPException(410, "Datei ist nicht mehr vorhanden")
        return FileResponse(path, filename=document["original_name"], media_type=document["media_type"] or "application/octet-stream")

    @app.post("/knowledge/{document_id}/delete")
    def delete_knowledge(document_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            document = connection.execute("SELECT * FROM knowledge_documents WHERE id=? AND owner=?", (document_id, owner)).fetchone()
            if not document:
                raise HTTPException(404, "Wissensdokument nicht gefunden")
            connection.execute("DELETE FROM knowledge_documents WHERE id=?", (document_id,))
        (settings.data_dir / "knowledge" / document["stored_name"]).unlink(missing_ok=True)
        return RedirectResponse("/#knowledge", status_code=303)

    @app.post("/inventory/import")
    async def import_inventory(file: UploadFile = File(...), x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        original_name = Path(file.filename or "bestand").name
        suffix = Path(original_name).suffix.lower()
        if suffix not in {".csv", ".xlsx"}:
            raise HTTPException(415, "Bestandslisten müssen CSV- oder XLSX-Dateien sein")
        content = await file.read(settings.max_upload_bytes + 1)
        if len(content) > settings.max_upload_bytes:
            raise HTTPException(413, "Datei ist zu groß")
        stored_name = f"{secrets.token_hex(16)}{suffix}"
        path = settings.data_dir / "inventory" / stored_name
        path.write_bytes(content)
        try:
            items = parse_inventory(extract_text(path), original_name)
        finally:
            path.unlink(missing_ok=True)
        if not items:
            raise HTTPException(422, "Keine Bestandspositionen erkannt; benötigt werden Artikelnummer, Bezeichnung und Bestand")
        with database.connect() as connection:
            for item in items:
                connection.execute(
                    "INSERT INTO inventory_items(owner, sku, description, stock, unit, source_name, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(owner, sku) DO UPDATE SET description=excluded.description, stock=excluded.stock, unit=excluded.unit, source_name=excluded.source_name, updated_at=excluded.updated_at",
                    (owner, item["sku"], item["description"], item["stock"], item["unit"], item["source_name"], now()),
                )
        return RedirectResponse("/#inventory", status_code=303)

    @app.post("/inventory/{item_id}/delete")
    def delete_inventory_item(item_id: int, x_forwarded_user: str | None = Header(None), x_user: str | None = Header(None)):
        owner = current_user(x_forwarded_user, x_user)
        with database.connect() as connection:
            cursor = connection.execute("DELETE FROM inventory_items WHERE id=? AND owner=?", (item_id, owner))
            if not cursor.rowcount:
                raise HTTPException(404, "Bestandsposition nicht gefunden")
        return RedirectResponse("/#inventory", status_code=303)

    return app


app = create_app()
