from __future__ import annotations

from csv import reader, Sniffer, Error as CSVError
from email import policy
from email.parser import BytesParser
from io import BytesIO
from pathlib import Path

import fitz
from docx import Document
from openpyxl import load_workbook
from PIL import Image
from pypdf import PdfReader
import pytesseract


ALLOWED_EXTENSIONS = {".txt", ".md", ".csv", ".pdf", ".docx", ".xlsx", ".eml", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}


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
            sample = handle.read(8192)
            handle.seek(0)
            try:
                delimiter = Sniffer().sniff(sample, delimiters=";,\t|").delimiter
            except CSVError:
                delimiter = ";" if sample and ";" in sample.splitlines()[0] else ","
            return "\n".join(" | ".join(row) for row in reader(handle, delimiter=delimiter))
    if suffix == ".docx":
        document = Document(path)
        paragraphs = [p.text for p in document.paragraphs if p.text.strip()]
        tables = [" | ".join(str(cell.text) for cell in row.cells) for table in document.tables for row in table.rows]
        return "\n".join(paragraphs + tables)
    if suffix == ".xlsx":
        workbook = load_workbook(path, read_only=True, data_only=True)
        lines: list[str] = []
        try:
            for sheet in workbook.worksheets:
                lines.append(f"[Tabelle: {sheet.title}]")
                for row in sheet.iter_rows(values_only=True):
                    if any(value is not None for value in row):
                        lines.append(" | ".join("" if value is None else str(value) for value in row))
        finally:
            workbook.close()
        return "\n".join(lines)
    if suffix == ".eml":
        message = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
        parts = [f"Betreff: {message.get('subject', '')}", f"Von: {message.get('from', '')}"]
        body = message.get_body(preferencelist=("plain",)) if message.is_multipart() else message
        if body:
            parts.append(body.get_content())
        return "\n".join(parts)
    if suffix == ".pdf":
        text = "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
        if len(text.strip()) >= 40:
            return text
        pages: list[str] = []
        with fitz.open(path) as pdf:
            for page in pdf:
                pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                pages.append(_ocr_image(Image.open(BytesIO(pixmap.tobytes("png")))))
        return "\n".join(pages)
    with Image.open(path) as image:
        return _ocr_image(image)
