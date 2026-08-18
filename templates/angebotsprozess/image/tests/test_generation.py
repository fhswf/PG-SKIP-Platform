from pathlib import Path

from docx import Document

from app.generation import classify_requirement, create_offer_docx, create_technical_docx, initial_sections
from app.template_library import SUPPORTED_PLACEHOLDERS, preview_docx


def requirement(text: str, category: str) -> dict:
    return {"requirement_text": text, "category": category, "source_locator": "Testquelle"}


def test_requirements_are_assigned_to_distinct_business_sections():
    requirements = [
        requirement("Die Steuerung muss mit einer Siemens S7-1500 ausgeführt werden.", "Material"),
        requirement("Das Angebot muss bis zum 15. September vorliegen.", "Kaufmännische Anforderung"),
        requirement("Die Verpackungsmaterialien werden kundenseitig bereitgestellt.", "Kundenseitige Leistungen"),
    ]

    assert [classify_requirement(item) for item in requirements] == [
        "material", "commercial", "customer"
    ]

    sections = {item["section_type"]: item["content"] for item in initial_sections(
        {"customer": "Muster GmbH", "project_name": "Verpackungslinie"}, requirements
    )}
    assert "S7-1500" in sections["material"]
    assert "15. September" not in sections["material"]
    assert "15. September" in sections["commercial"]
    assert "kundenseitig" in sections["customer"]


def test_legacy_categories_are_mapped_to_canonical_sections():
    assert classify_requirement(requirement(
        "Der Kunde muss die Energieversorgung bauseitig bereitstellen.", "Technisch"
    )) == "customer"
    assert classify_requirement(requirement(
        "Das Gesamtbudget darf 450.000 EUR nicht überschreiten.", "Kaufmännisch"
    )) == "commercial"
    assert classify_requirement(requirement(
        "Ein zusätzliches Bedienpanel ist erforderlich.", "Technisch"
    )) == "material"


def test_sample_offer_template_contains_and_replaces_all_placeholders(tmp_path):
    template = Path(__file__).parents[2] / "testdata" / "07_angebotsvorlage_skip.docx"
    preview = preview_docx(template)
    assert set(preview["placeholders"]) == set(SUPPORTED_PLACEHOLDERS)
    assert not preview["unsupported_placeholders"]

    sections = {
        key: {"title": title, "content": f"Inhalt {key}"}
        for key, title in {
            "material": "Material",
            "commercial": "Kaufmännische Anforderung",
            "customer": "Kundenseitige Leistungen",
        }.items()
    }
    output = tmp_path / "angebot.docx"
    create_offer_docx({
        "customer": "Muster GmbH",
        "project_name": "Verpackungslinie",
        "offer_number": "ANG-42",
        "currency": "EUR",
        "requested_delivery": "2026-11-30",
    }, sections, output, template)

    generated = Document(output)
    text = "\n".join(paragraph.text for paragraph in generated.paragraphs)
    text += "\n" + "\n".join(cell.text for table in generated.tables for row in table.rows for cell in row.cells)
    assert "{{" not in text
    assert all(value in text for value in ("Muster GmbH", "Verpackungslinie", "ANG-42", "EUR", "2026-11-30"))


def test_technical_description_prefers_prose_and_keeps_structured_lists(tmp_path):
    output = tmp_path / "technik.docx"
    create_technical_docx(
        {"customer": "Muster GmbH", "project_name": "Verpackungslinie", "offer_number": "ANG-42"},
        {"material": {"content": (
            "• Die Steuerung wird mit einer Siemens S7-1500 ausgeführt.\n"
            "• Die Bedienoberfläche unterstützt Deutsch und Englisch.\n\n"
            "• 10 | S7-1515 | SPS Siemens S7-1500 | 1 Stk."
        )}},
        output,
    )

    document = Document(output)
    paragraphs = [paragraph for paragraph in document.paragraphs if paragraph.text.strip()]
    prose = next(paragraph for paragraph in paragraphs if "Die Steuerung" in paragraph.text)
    assert "Die Bedienoberfläche" in prose.text
    assert prose.style.name != "List Bullet"
    structured = next(paragraph for paragraph in paragraphs if "10 | S7-1515" in paragraph.text)
    assert structured.style.name == "List Bullet"
