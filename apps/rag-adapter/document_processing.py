
from __future__ import annotations

from io import BytesIO
from pathlib import PurePath

import fitz
from docx import Document


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".markdown"}


def extract_document(filename: str, content: bytes) -> str:
    """Extrahiert Text aus unterstützten Dokumentformaten."""
    extension = PurePath(filename).suffix.lower()

    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Nicht unterstütztes Dateiformat: {extension or '(ohne Endung)'}"
        )

    if not content:
        raise ValueError("Die hochgeladene Datei ist leer.")

    if extension == ".pdf":
        with fitz.open(stream=content, filetype="pdf") as pdf:
            return "\n".join(page.get_text() for page in pdf)

    if extension == ".docx":
        document = Document(BytesIO(content))
        paragraphs = [p.text for p in document.paragraphs if p.text.strip()]

        for table in document.tables:
            for row in table.rows:
                paragraphs.append(" | ".join(cell.text for cell in row.cells))

        return "\n".join(paragraphs)

    return content.decode("utf-8-sig", errors="replace")


def split_text(
    text: str,
    chunk_size: int = 1000,
    overlap: int = 150,
) -> list[str]:
    """Teilt Text in überlappende Chunks auf."""
    if chunk_size <= 0:
        raise ValueError("chunk_size muss größer als 0 sein.")

    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap muss zwischen 0 und chunk_size liegen.")

    normalized = "\n".join(
        line.strip() for line in text.splitlines() if line.strip()
    )

    if not normalized:
        return []

    chunks: list[str] = []
    start = 0

    while start < len(normalized):
        end = min(start + chunk_size, len(normalized))
        chunks.append(normalized[start:end])

        if end == len(normalized):
            break

        start = end - overlap

    return chunks
