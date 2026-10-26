"""Routes for offer documents, draft texts and email preparation."""
from __future__ import annotations

from email.message import EmailMessage
from email.utils import parseaddr
import smtplib

from fastapi import Depends, Form, HTTPException
from fastapi.responses import FileResponse, RedirectResponse

from ..db import now


def register_routes(app, context):
    settings = context.settings
    database = context.database
    user = context.user
    get_process = context.get_process
    render_exports = context.processing.render_exports
    refresh_exports = context.processing.refresh_exports
    generate_outputs = context.processing.generate_outputs

    @app.post("/processes/{process_id}/generate")
    def generate(process_id: int, template_id: str = Form(""), owner: str = Depends(user)):
        try:
            selected_template_id = int(template_id) if template_id else None
        except ValueError as exc:
            raise HTTPException(422, "Ungültige Vorlagen-ID") from exc
        generate_outputs(process_id, owner, selected_template_id)
        return RedirectResponse(f"/processes/{process_id}", status_code=303)

    @app.post('/processes/{process_id}/technical-description')
    def technical_description(process_id: int, owner: str = Depends(user)):
        with database.connect() as connection:
            process = get_process(connection, process_id, owner)
            running = connection.execute("SELECT 1 FROM jobs WHERE process_id=? AND status IN ('queued','running')", (process_id,)).fetchone()
            if running or process['status'] in {'Analyse läuft', 'Automatische Verarbeitung läuft'}:
                raise HTTPException(409, 'Die laufende Verarbeitung zuerst abwarten.')
            if not connection.execute("SELECT 1 FROM draft_sections WHERE process_id=? AND section_type='material'", (process_id,)).fetchone():
                raise HTTPException(409, 'Zuerst die Kundendokumente verarbeiten.')
        description = refresh_exports(process_id, force_technical=True)
        if description:
            with database.connect() as connection:
                database.audit(connection, process_id, owner, 'Technische Beschreibung erstellt', description['mode'])
        return RedirectResponse(f'/processes/{process_id}?offer_view=documents#offer', status_code=303)

    @app.post("/processes/{process_id}/sections/{section_id}")
    def update_section(process_id: int, section_id: int, title: str = Form(min_length=1), content: str = Form(min_length=1), owner: str = Depends(user)):
        with database.connect() as connection:
            get_process(connection, process_id, owner)
            cursor = connection.execute("UPDATE draft_sections SET title=?, content=?, updated_at=? WHERE id=? AND process_id=?", (title.strip(), content.strip(), now(), section_id, process_id))
            if not cursor.rowcount:
                raise HTTPException(404, "Entwurfsabschnitt nicht gefunden")
            database.audit(connection, process_id, owner, "Entwurfstext bearbeitet", title.strip())
        refresh_exports(process_id)
        return RedirectResponse(f"/processes/{process_id}?offer_view=texts&section={section_id}&offer_saved=text#offer", status_code=303)

    @app.get("/processes/{process_id}/artifacts/{artifact_id}")
    def download(process_id: int, artifact_id: int, owner: str = Depends(user)):
        with database.connect() as connection:
            get_process(connection, process_id, owner)
            artifact = connection.execute("SELECT * FROM generated_artifacts WHERE id=? AND process_id=?", (artifact_id, process_id)).fetchone()
            if not artifact:
                raise HTTPException(404, "Export nicht gefunden")
        path = settings.data_dir / "exports" / artifact["stored_name"]
        if not path.is_file():
            raise HTTPException(404, "Exportdatei nicht gefunden")
        render_exports(process_id)
        return FileResponse(path, filename=artifact["filename"], media_type="application/octet-stream")

    @app.post("/processes/{process_id}/email")
    def save_email_draft(process_id: int, recipient: str = Form(min_length=3), subject: str = Form(min_length=1), body: str = Form(min_length=1), attachment_ids: list[int] = Form(default=[]), owner: str = Depends(user)):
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
        return RedirectResponse(f"/processes/{process_id}?offer_view=email&offer_saved=email#offer", status_code=303)

    @app.post("/processes/{process_id}/email/send")
    def send_email(process_id: int, confirm: bool = Form(False), owner: str = Depends(user)):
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
        if attachments:
            render_exports(process_id)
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
        return RedirectResponse(f"/processes/{process_id}?offer_view=email&offer_saved=sent#offer", status_code=303)
