from __future__ import annotations

from io import BytesIO
from pathlib import Path
import hashlib
import re
from zipfile import BadZipFile

from .editor import document_html
from docx import Document
from docx.opc.exceptions import PackageNotFoundError


SUPPORTED_PLACEHOLDERS = (
    "{{KUNDE}}",
    "{{PROJEKT}}",
    "{{ANGEBOTSNUMMER}}",
    "{{WAEHRUNG}}",
    "{{LIEFERTERMIN}}",
    "{{GESAMTBETRAG}}",
)
PLACEHOLDER_PATTERN = re.compile(r"\{\{[A-Z0-9_]+\}\}")


def validate_docx(content: bytes) -> None:
    try:
        Document(BytesIO(content))
    except (BadZipFile, PackageNotFoundError, ValueError, KeyError) as exc:
        raise ValueError("Die Datei ist kein gültiges DOCX-Dokument.") from exc


def preview_docx(path: Path) -> dict:
    try:
        document = Document(path)
    except (BadZipFile, PackageNotFoundError, ValueError, KeyError) as exc:
        raise ValueError("Vorlagendatei kann nicht gelesen werden.") from exc
    paragraphs = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
    tables = [
        [[cell.text.strip() for cell in row.cells] for row in table.rows]
        for table in document.tables
    ]
    all_text = "\n".join(paragraphs)
    all_text += "\n" + "\n".join(
        " | ".join(cell for cell in row)
        for table in tables
        for row in table
    )
    placeholders = sorted(set(PLACEHOLDER_PATTERN.findall(all_text)))
    return {
        "editor_html": document_html(document),
        "revision": hashlib.sha256(path.read_bytes()).hexdigest(),
        "paragraphs": paragraphs,
        "tables": tables,
        "placeholders": placeholders,
        "supported_placeholders": SUPPORTED_PLACEHOLDERS,
        "unsupported_placeholders": [item for item in placeholders if item not in SUPPORTED_PLACEHOLDERS],
        "missing_placeholders": [item for item in SUPPORTED_PLACEHOLDERS if item not in placeholders],
    }
