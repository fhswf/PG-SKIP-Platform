from __future__ import annotations

from pathlib import Path
import re

from docx import Document
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from .analysis import classify_category
from .pricing import match_price


SECTION_TITLES = {
    "material": "Material",
    "commercial": "Kaufmännische Anforderung",
    "customer": "Kundenseitige Leistungen",
}


def safe_slug(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9_.-]+", "-", value.strip())
    return value.strip("-.")[:80] or "angebot"


def _replace_placeholders(document: Document, values: dict[str, str]) -> None:
    for paragraph in document.paragraphs:
        for key, value in values.items():
            if key in paragraph.text:
                paragraph.text = paragraph.text.replace(key, value)
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for key, value in values.items():
                    if key in cell.text:
                        cell.text = cell.text.replace(key, value)


def classify_requirement(requirement: dict) -> str:
    """Assign one of the three canonical categories to a released requirement."""
    category = classify_category(requirement["requirement_text"], requirement.get("category", ""))
    return {
        "Material": "material",
        "Kaufmännische Anforderung": "commercial",
        "Kundenseitige Leistungen": "customer",
    }[category]


def _bullets(items: list[dict], fallback: str) -> str:
    return "\n".join(f"• {item['requirement_text']}" for item in items) or fallback


def initial_sections(process: dict, requirements: list[dict]) -> list[dict]:
    grouped: dict[str, list[dict]] = {key: [] for key in SECTION_TITLES}
    for requirement in requirements:
        grouped[classify_requirement(requirement)].append(requirement)
    contents = {
        "material": _bullets(grouped["material"], "Keine Materialanforderungen vorhanden."),
        "commercial": _bullets(grouped["commercial"], "Keine kaufmännischen Anforderungen vorhanden."),
        "customer": _bullets(grouped["customer"], "Keine kundenseitigen Leistungen vorhanden."),
    }
    return [{"section_type": key, "title": SECTION_TITLES[key], "content": contents[key], "sort_order": index} for index, key in enumerate(SECTION_TITLES)]


def initial_bom(requirements: list[dict], price_entries: list[dict] | None = None, currency: str = "EUR") -> list[dict]:
    candidates = [item for item in requirements if item["category"] == "Material"] or requirements
    result = []
    for index, item in enumerate(candidates, 1):
        price = match_price(item["requirement_text"], price_entries or [], currency)
        result.append({
            "position": index * 10,
            "category": item["category"],
            "description": item["requirement_text"],
            "quantity": 1,
            "unit": price["unit"] if price else "Stk.",
            "source_locator": item["source_locator"],
            "unit_price": price["unit_price"] if price else None,
            "price_currency": price["currency"] if price else currency,
            "price_source": price["source_locator"] if price else "",
        })
    return result


def create_offer_docx(process: dict, sections: dict[str, dict], output: Path, template: Path | None = None, items: list[dict] | None = None) -> None:
    document = Document(template) if template else Document()
    values = {
        "{{KUNDE}}": process["customer"], "{{PROJEKT}}": process["project_name"],
        "{{ANGEBOTSNUMMER}}": process["offer_number"], "{{WAEHRUNG}}": process["currency"],
        "{{LIEFERTERMIN}}": process["requested_delivery"] or "nach Vereinbarung",
    }
    if template:
        _replace_placeholders(document, values)
    else:
        document.add_heading(f"Angebot {process['offer_number']}", 0)
        document.add_paragraph(f"Kunde: {process['customer']} | Projekt: {process['project_name']} | Währung: {process['currency']}")
    for key in ("commercial", "material", "customer"):
        section = sections[key]
        document.add_heading(section["title"], level=1)
        document.add_paragraph(section["content"])
    items = items or []
    document.add_heading("Preise", level=1)
    if items:
        table = document.add_table(rows=1, cols=6)
        table.style = "Table Grid"
        for cell, title in zip(table.rows[0].cells, ("Pos.", "Material / Leistung", "Menge", "Einzelpreis", "Gesamtpreis", "Währung")):
            cell.text = title
        total = 0.0
        complete = True
        for item in items:
            row = table.add_row().cells
            unit_price = item.get("unit_price")
            item_total = float(item["quantity"]) * float(unit_price) if unit_price is not None else None
            complete = complete and item_total is not None
            if item_total is not None:
                total += item_total
            values = (
                str(item["position"]), item["description"], f"{item['quantity']:g} {item['unit']}",
                f"{unit_price:,.2f}" if unit_price is not None else "Preis noch zu prüfen",
                f"{item_total:,.2f}" if item_total is not None else "–", item.get("price_currency") or process["currency"],
            )
            for cell, value in zip(row, values):
                cell.text = value
        if complete:
            document.add_paragraph(f"Gesamtpreis netto: {total:,.2f} {process['currency']}")
        else:
            document.add_paragraph("Der Gesamtpreis kann erst nach Prüfung aller noch fehlenden Einzelpreise ausgewiesen werden.")
    else:
        document.add_paragraph("Es liegen noch keine bepreisten Positionen vor.")
    document.save(output)


def _ensure_sentence(text: str) -> str:
    text = text.strip()
    return text if not text or text.endswith((".", "!", "?", ":")) else f"{text}."


def _is_structured_list_item(text: str) -> bool:
    return " | " in text or bool(re.match(r"^(?:pos(?:ition)?\.?\s*)?\d+\s*[:.-]\s+", text, re.I))


def _add_technical_content(document: Document, content: str) -> None:
    prose_buffer: list[str] = []

    def flush_prose() -> None:
        nonlocal prose_buffer
        while prose_buffer:
            paragraph_sentences: list[str] = []
            paragraph_length = 0
            while prose_buffer and len(paragraph_sentences) < 4:
                sentence = prose_buffer[0]
                if paragraph_sentences and paragraph_length + len(sentence) > 700:
                    break
                paragraph_sentences.append(prose_buffer.pop(0))
                paragraph_length += len(sentence)
            document.add_paragraph(" ".join(paragraph_sentences))

    for raw_line in content.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            flush_prose()
            continue
        text = re.sub(r"^[•*-]\s*", "", stripped).strip()
        if not text:
            continue
        if _is_structured_list_item(text):
            flush_prose()
            document.add_paragraph(text, style="List Bullet")
        else:
            prose_buffer.append(_ensure_sentence(text))
    flush_prose()


def create_technical_docx(process: dict, sections: dict[str, dict], output: Path) -> None:
    document = Document()
    document.add_heading(f"Technische Beschreibung – {process['project_name']}", 0)
    document.add_paragraph(f"Kunde: {process['customer']} | Angebot: {process['offer_number']}")
    document.add_paragraph(
        "Die nachfolgende Beschreibung fasst die freigegebenen technischen und materiellen "
        "Anforderungen für die angebotene Ausführung zusammen."
    )
    document.add_heading("Technische Ausführung", level=1)
    _add_technical_content(document, sections["material"]["content"])
    document.save(output)


def create_bom_xlsx(process: dict, items: list[dict], output: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Materialvorschlag"
    sheet.append(["Pos.", "Kategorie", "Material / Leistung", "Menge", "Einheit", "Einzelpreis", "Gesamtpreis", "Währung", "Preisquelle", "Anforderungsquelle", "Freigabestatus"])
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="31546D")
    for item in items:
        unit_price = item.get("unit_price")
        total = item["quantity"] * unit_price if unit_price is not None else None
        sheet.append([item["position"], item["category"], item["description"], item["quantity"], item["unit"], unit_price, total, item.get("price_currency") or process["currency"], item.get("price_source", ""), item["source_locator"], "Preis übernommen – Prüfung erforderlich" if unit_price is not None else "Preis fehlt – Prüfung erforderlich"])
    sheet.freeze_panes = "A2"
    for column, width in {"A": 8, "B": 18, "C": 60, "D": 10, "E": 12, "F": 14, "G": 14, "H": 12, "I": 42, "J": 42, "K": 32}.items():
        sheet.column_dimensions[column].width = width
    for row in range(2, sheet.max_row + 1):
        sheet.cell(row, 6).number_format = '#,##0.00'
        sheet.cell(row, 7).number_format = '#,##0.00'
    meta = workbook.create_sheet("Kopfdaten")
    for row in (("Kunde", process["customer"]), ("Projekt", process["project_name"]), ("Angebotsnummer", process["offer_number"]), ("Währung", process["currency"])):
        meta.append(row)
    workbook.save(output)
