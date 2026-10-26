"""PDF text extraction and scan fallback use the same PDF engine."""
import fitz
import pytest

from app.extraction import extract_text


def test_pdf_keeps_text_from_all_pages_without_ocr(tmp_path, monkeypatch):
    path = tmp_path / "maintenance.pdf"
    paragraphs = [
        "Vorbeugende Wartung: Beide Spannmodule und den Filterdruckregler pruefen.",
        "Ersatzteile werden nur nach vorheriger Abstimmung mit dem Kunden ausgetauscht.",
    ]
    with fitz.open() as document:
        for paragraph in paragraphs:
            document.new_page().insert_text((50, 50), paragraph)
        document.save(path)

    def unexpected_ocr(image):
        pytest.fail("Text-PDF darf keine OCR benoetigen")

    monkeypatch.setattr("app.extraction._ocr_image", unexpected_ocr)
    text = extract_text(path)
    assert all(paragraph in text for paragraph in paragraphs)
    assert text.index(paragraphs[0]) < text.index(paragraphs[1])


def test_scanned_pdf_renders_each_page_for_ocr(tmp_path, monkeypatch):
    path = tmp_path / "scan.pdf"
    with fitz.open() as document:
        document.new_page(width=200, height=100)
        document.new_page(width=300, height=100)
        document.save(path)
    rendered = []

    def ocr(image):
        rendered.append(image.size)
        return f"Seite {len(rendered)}"

    monkeypatch.setattr("app.extraction._ocr_image", ocr)
    assert extract_text(path) == "Seite 1\nSeite 2"
    assert rendered == [(400, 200), (600, 200)]
