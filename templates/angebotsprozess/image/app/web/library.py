"""Internal document library upload, download and deletion endpoints."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import secrets

from fastapi import Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse

from ..catalog.imports import ImportProblem, library_context, parse_workbook, save_imports
from ..documents.extraction import ALLOWED_EXTENSIONS, extract_text


async def _prepare_uploads(files, document_type, settings):
    """Validate the entire structured/reference batch before changing the library."""
    if document_type not in {"Automatisch", "Referenzdokument"}:
        raise ImportProblem("Nicht unterstützter Dokumenttyp. Kalkulationsdaten benötigen das aktuelle strukturierte XLSX-Format.")
    if not 1 <= len(files) <= 10:
        raise ImportProblem("Bitte eine bis zehn Dateien auswählen.")
    structured, references = [], []
    total = 0
    with TemporaryDirectory(prefix="library-upload-", dir=settings.data_dir / "internal") as temporary:
        for uploaded in files:
            filename = Path((uploaded.filename or "datei").replace("\\", "/")).name
            suffix = Path(filename).suffix.lower()
            if suffix not in ALLOWED_EXTENSIONS:
                raise ImportProblem(f"{filename}: Nicht unterstützter Dateityp.")
            content = await uploaded.read(settings.max_upload_bytes + 1)
            if len(content) > settings.max_upload_bytes:
                raise ImportProblem(f"{filename}: Datei überschreitet die erlaubte Uploadgröße.")
            total += len(content)
            if total > 50 * 1024 * 1024:
                raise ImportProblem("Der gemeinsame Upload darf höchstens 50 MB groß sein.")
            dataset = parse_workbook(content, filename) if suffix == ".xlsx" else None
            if dataset is not None and document_type == "Automatisch":
                structured.append((dataset, content, uploaded.content_type))
                continue
            if suffix in {".xlsx", ".csv"} and document_type != "Referenzdokument":
                raise ImportProblem(
                    f"{filename}: Kalkulationsdaten benötigen das strukturierte XLSX-Format angebot_kalkulation 1.0.0 "
                    "mit MATERIAL oder KALKULATION. Zum reinen Speichern unter Upload-Optionen „Referenzdokument“ auswählen."
                )
            path = Path(temporary) / (secrets.token_hex(12) + suffix)
            path.write_bytes(content)
            try:
                text = extract_text(path)
            except Exception as exc:
                raise ImportProblem(f"{filename}: Datei konnte nicht übernommen werden: {str(exc)[:300]}") from exc
            references.append({"filename": filename, "content": content, "suffix": suffix,
                               "media_type": uploaded.content_type, "text": text})
    return structured, references


def register_routes(app, context):
    settings = context.settings
    database = context.database
    templates = context.templates
    user = context.user

    @app.get("/internal-documents", response_class=HTMLResponse)
    def internal_library(request: Request, owner: str = Depends(user)):
        with database.connect() as connection:
            context = library_context(connection, owner)
        return templates.TemplateResponse(request, "internal_library.html", context)

    @app.post("/internal-documents")
    async def upload_internal_document(
        request: Request,
        document_type: str = Form("Automatisch"), files: list[UploadFile] | None = File(None),
        file: UploadFile | None = File(None), replace: bool = Form(False),
        owner: str = Depends(user),
    ):
        selected_files = list(files or [])
        if file is not None:
            selected_files.append(file)
        try:
            structured, references = await _prepare_uploads(selected_files, document_type, settings)
            save_imports(database, settings, owner, structured, replace=replace, references=references)
        except ImportProblem as exc:
            with database.connect() as connection:
                context = library_context(connection, owner)
            return templates.TemplateResponse(request, 'internal_library.html',
                {**context, 'import_error': str(exc), 'upload_document_type': document_type, 'upload_replace': replace}, status_code=422)
        return RedirectResponse('/internal-documents', status_code=303)

    @app.get("/internal-documents/{document_id}/download")
    def download_internal_document(document_id: int, owner: str = Depends(user)):
        with database.connect() as connection:
            document = connection.execute("SELECT * FROM internal_documents WHERE id=? AND owner=?", (document_id, owner)).fetchone()
        if not document:
            raise HTTPException(404, "Internes Dokument nicht gefunden")
        path = settings.data_dir / "internal" / document["stored_name"]
        if not path.is_file():
            raise HTTPException(410, "Interne Datei ist nicht mehr vorhanden")
        return FileResponse(path, filename=document["original_name"], media_type=document["media_type"] or "application/octet-stream")

    @app.post("/internal-documents/{document_id}/delete")
    def delete_internal_document(document_id: int, owner: str = Depends(user)):
        with database.connect() as connection:
            document = connection.execute("SELECT * FROM internal_documents WHERE id=? AND owner=?", (document_id, owner)).fetchone()
            if not document:
                raise HTTPException(404, "Internes Dokument nicht gefunden")
            connection.execute("DELETE FROM internal_documents WHERE id=?", (document_id,))
        (settings.data_dir / "internal" / document["stored_name"]).unlink(missing_ok=True)
        return RedirectResponse("/internal-documents", status_code=303)
