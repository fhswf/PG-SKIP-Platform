"""Routes for reusable offer templates and their document editor."""
from __future__ import annotations

from pathlib import Path
import secrets

from fastapi import Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from ..db import now
from ..documents.editor import create_document, edit_document
from ..documents.templates import SUPPORTED_PLACEHOLDERS, preview_docx, validate_docx


def register_routes(app, context):
    settings = context.settings
    database = context.database
    templates = context.templates
    user = context.user
    get_document_template = context.get_document_template

    async def read_template(file: UploadFile) -> bytes:
        if Path(file.filename or "").suffix.lower() != ".docx":
            raise HTTPException(415, "Vorlagen müssen DOCX-Dateien sein")
        content = await file.read(settings.max_upload_bytes + 1)
        if len(content) > settings.max_upload_bytes:
            raise HTTPException(413, "Vorlage ist zu groß")
        try:
            validate_docx(content)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return content

    def store_template(content: bytes) -> str:
        stored_name = f"{secrets.token_hex(16)}.docx"
        (settings.data_dir / "templates" / stored_name).write_bytes(content)
        return stored_name

    @app.get("/templates", response_class=HTMLResponse)
    def template_library(request: Request, owner: str = Depends(user)):
        with database.connect() as connection:
            reusable_templates = connection.execute(
                "SELECT t.*, COUNT(p.id) AS usage_count FROM document_templates t "
                "LEFT JOIN offer_processes p ON p.selected_template_id=t.id "
                "WHERE t.owner=? GROUP BY t.id ORDER BY t.updated_at DESC, t.id DESC",
                (owner,),
            ).fetchall()
        return templates.TemplateResponse(request, "template_library.html", {"reusable_templates": reusable_templates, "supported_placeholders": SUPPORTED_PLACEHOLDERS})

    @app.get("/templates/new", response_class=HTMLResponse)
    def new_template(request: Request):
        return templates.TemplateResponse(request, "template_new.html", {"preview": {"editor_html": "<p><br></p>"}, "supported_placeholders": SUPPORTED_PLACEHOLDERS})

    @app.post("/templates/new")
    def create_template(display_name: str = Form(min_length=1), description: str = Form(""), content_html: str = Form(""), owner: str = Depends(user)):
        name = display_name.strip()[:150]
        if not name:
            raise HTTPException(422, "Bitte einen Namen für die Vorlage angeben.")
        if len(content_html.encode("utf-8")) > settings.max_upload_bytes:
            raise HTTPException(413, "Vorlage ist zu groß")
        try:
            content = create_document(content_html)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        stored_name = store_template(content)
        path = settings.data_dir / "templates" / stored_name
        stamp = now()
        try:
            with database.connect() as connection:
                cursor = connection.execute(
                    "INSERT INTO document_templates(owner, name, description, stored_name, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (owner, name, description.strip()[:1000], stored_name, stamp, stamp),
                )
                template_id = cursor.lastrowid
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return RedirectResponse(f"/templates/{template_id}", status_code=303)

    @app.post("/templates/{template_id}/content")
    def update_template_content(template_id: int, content_html: str = Form(...), revision: str = Form(...), owner: str = Depends(user)):
        if len(content_html.encode('utf-8')) > settings.max_upload_bytes:
            raise HTTPException(413, "Vorlage ist zu groß")
        with database.connect() as connection:
            template_row = get_document_template(connection, template_id, owner)
            path = settings.data_dir / "templates" / template_row["stored_name"]
            if not path.is_file():
                raise HTTPException(410, "Vorlagendatei ist nicht mehr vorhanden")
            try:
                content = edit_document(path, content_html, revision)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
            new_name = store_template(content)
            connection.execute("UPDATE document_templates SET stored_name=?, updated_at=? WHERE id=?", (new_name, now(), template_id))
        path.unlink(missing_ok=True)
        return RedirectResponse(f"/templates/{template_id}", status_code=303)

    @app.post("/templates")
    async def upload_template(display_name: str = Form(""), description: str = Form(""), file: UploadFile = File(...), owner: str = Depends(user)):
        content = await read_template(file)
        stored_name = store_template(content)
        stamp = now()
        name = display_name.strip()[:150] or Path(file.filename or "vorlage.docx").name
        with database.connect() as connection:
            connection.execute(
                "INSERT INTO document_templates(owner, name, description, stored_name, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (owner, name, description.strip()[:1000], stored_name, stamp, stamp),
            )
        return RedirectResponse("/templates", status_code=303)

    @app.get("/templates/{template_id}", response_class=HTMLResponse)
    def template_detail(request: Request, template_id: int, owner: str = Depends(user)):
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
    def download_template(template_id: int, owner: str = Depends(user)):
        with database.connect() as connection:
            template_row = get_document_template(connection, template_id, owner)
        path = settings.data_dir / "templates" / template_row["stored_name"]
        if not path.is_file():
            raise HTTPException(410, "Vorlagendatei ist nicht mehr vorhanden")
        filename = template_row["name"] if template_row["name"].lower().endswith(".docx") else f"{template_row['name']}.docx"
        return FileResponse(path, filename=filename, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")

    @app.post("/templates/{template_id}/metadata")
    def update_template_metadata(template_id: int, display_name: str = Form(min_length=1), description: str = Form(""), owner: str = Depends(user)):
        with database.connect() as connection:
            get_document_template(connection, template_id, owner)
            connection.execute(
                "UPDATE document_templates SET name=?, description=?, updated_at=? WHERE id=?",
                (display_name.strip()[:150], description.strip()[:1000], now(), template_id),
            )
        return RedirectResponse(f"/templates/{template_id}", status_code=303)

    @app.post("/templates/{template_id}/replace")
    async def replace_template(template_id: int, file: UploadFile = File(...), owner: str = Depends(user)):
        content = await read_template(file)
        with database.connect() as connection:
            template_row = get_document_template(connection, template_id, owner)
        new_stored_name = store_template(content)
        with database.connect() as connection:
            connection.execute("UPDATE document_templates SET stored_name=?, updated_at=? WHERE id=?", (new_stored_name, now(), template_id))
        (settings.data_dir / "templates" / template_row["stored_name"]).unlink(missing_ok=True)
        return RedirectResponse(f"/templates/{template_id}", status_code=303)

    @app.post("/templates/{template_id}/delete")
    def delete_template(template_id: int, owner: str = Depends(user)):
        with database.connect() as connection:
            template_row = get_document_template(connection, template_id, owner)
            if template_row["usage_count"]:
                raise HTTPException(409, "Vorlage wird noch von einem Angebotsentwurf verwendet")
            connection.execute("DELETE FROM document_templates WHERE id=?", (template_id,))
        (settings.data_dir / "templates" / template_row["stored_name"]).unlink(missing_ok=True)
        return RedirectResponse("/templates", status_code=303)
