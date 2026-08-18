from __future__ import annotations

from csv import reader
from io import BytesIO
from pathlib import Path

import fitz
from docx import Document
from openpyxl import load_workbook
from PIL import Image
from pypdf import PdfReader
import pytesseract


ALLOWED_EXTENSIONS = {".txt", ".md", ".csv", ".pdf", ".docx", ".xlsx", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}


def _ocr_image(image: Image.Image) -> str:
    try:
        return pytesseract.image_to_string(image, lang="deu+eng")
    except pytesseract.TesseractNotFoundError as exc:
        raise RuntimeError("OCR ist im Container nicht installiert") from exc


def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Dateityp {suffix or '(ohne Endung)'} wird nicht unterstützt")
    if suffix in {".txt", ".md"}:
        return path.read_text(encoding="utf-8", errors="replace")
    if suffix == ".csv":
        with path.open(encoding="utf-8-sig", errors="replace", newline="") as handle:
            return "\n".join(" | ".join(row) for row in reader(handle))
    if suffix == ".docx":
        document = Document(path)
        paragraphs = [p.text for p in document.paragraphs if p.text.strip()]
        tables = [" | ".join(cell.text for cell in row.cells) for table in document.tables for row in table.rows]
        return "\n".join(paragraphs + tables)
    if suffix == ".xlsx":
        workbook = load_workbook(path, read_only=True, data_only=True)
        try:
            return "\n".join(
                " | ".join("" if value is None else str(value) for value in row)
                for sheet in workbook.worksheets for row in sheet.iter_rows(values_only=True)
                if any(value is not None for value in row)
            )
        finally:
            workbook.close()
    if suffix == ".pdf":
        text = "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
        if len(text.strip()) >= 40:
            return text
        with fitz.open(path) as pdf:
            return "\n".join(
                _ocr_image(Image.open(BytesIO(page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False).tobytes("png"))))
                for page in pdf
            )
    with Image.open(path) as image:
        return _ocr_image(image)
