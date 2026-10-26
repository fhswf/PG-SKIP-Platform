from __future__ import annotations

from pathlib import Path
from copy import deepcopy
from decimal import Decimal
import re

from docx import Document
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from ..intelligence.analysis import classify_category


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


def _calculation_complete(calculation: dict) -> bool:
    complete = bool(calculation.get('complete')) and calculation.get('sales_price') is not None
    return complete and not calculation.get('missing')


def create_offer_docx(
    process: dict,
    sections: dict[str, dict],
    output: Path,
    template: Path | None = None,
    items: list[dict] | None = None,
    calculation: dict | None = None,
    cost_lines: list[dict] | None = None,
    solution_plans: list[dict] | None = None,
) -> None:
    document = Document(template) if template else Document()
    calculation = calculation or {}
    cost_lines = calculation.get('cost_lines', []) if cost_lines is None else cost_lines
    complete = _calculation_complete(calculation)
    total = Decimal(str(calculation['sales_price'])) if complete else Decimal('0.00')
    total_text = (f"{total:,.2f}".replace(',', '#').replace('.', ',').replace('#', '.') + f" {process['currency']}") if complete else 'Kalkulation offen'
    has_total_placeholder = any('{{GESAMTBETRAG}}' in paragraph.text for paragraph in document.paragraphs) or any('{{GESAMTBETRAG}}' in cell.text for table in document.tables for row in table.rows for cell in row.cells)
    values = {
        "{{KUNDE}}": process["customer"], "{{PROJEKT}}": process["project_name"],
        "{{ANGEBOTSNUMMER}}": process["offer_number"], "{{WAEHRUNG}}": process["currency"],
        "{{LIEFERTERMIN}}": process["requested_delivery"] or "nach Vereinbarung",
        "{{GESAMTBETRAG}}": total_text,
    }
    if template:
        _replace_placeholders(document, values)
    else:
        document.add_heading(f"Angebot {process['offer_number']}", 0)
        document.add_paragraph(f"Kunde: {process['customer']} | Projekt: {process['project_name']} | Währung: {process['currency']}")
    if not calculation.get('approved'):
        document.add_paragraph("Kalkulationsentwurf – fachliche Freigabe ausstehend")
    if not has_total_placeholder:
        metadata = next((table for table in document.tables if any('Angebotsnummer' in cell.text for row in table.rows for cell in row.cells)), None)
        if metadata is not None and len(metadata.columns) >= 2:
            existing = next((row for row in metadata.rows if 'gesamtbetrag' in row.cells[0].text.lower()), None)
            if existing is None:
                metadata._tbl.append(deepcopy(metadata.rows[-1]._tr))
                existing = metadata.rows[-1]
            for cell, value in zip(existing.cells, ('Gesamtbetrag netto', total_text)):
                paragraph = cell.paragraphs[0]
                for extra in list(cell.paragraphs)[1:]:
                    cell._tc.remove(extra._p)
                if paragraph.runs:
                    paragraph.runs[0].text = value
                    for run in paragraph.runs[1:]:
                        run.text = ''
                else:
                    paragraph.add_run(value)
        else:
            document.add_paragraph(f'Gesamtbetrag netto: {total_text}')
    for key in ("commercial", "material", "customer"):
        section = sections[key]
        document.add_heading(section["title"], level=1)
        document.add_paragraph(section["content"])
    if calculation.get('material_items'):
        document.add_heading("Lieferpositionen", level=1)
        for item in calculation['material_items']:
            quantity = format(Decimal(str(item['quantity'])), 'f')
            if '.' in quantity:
                quantity = quantity.rstrip('0').rstrip('.')
            document.add_paragraph(
                f"{quantity.replace('.', ',')} {item.get('unit', '')} {item.get('description', '')}".strip(),
                style="List Bullet",
            )
    services = [line for line in cost_lines if line.get('description')]
    if services:
        document.add_heading("Leistungsumfang", level=1)
        for line in services:
            document.add_paragraph(line['description'], style="List Bullet")
    plans = [plan for plan in (solution_plans or []) if plan.get('concept')]
    if plans:
        document.add_heading('Geplante Lieferausführung', level=1)
        for plan in plans:
            document.add_heading(plan['name'], level=2)
            document.add_paragraph(plan['concept'])
    document.add_heading("Gesamtpreis", level=1)
    if complete:
        document.add_paragraph(f"Gesamtpreis netto: {total_text}")
    else:
        document.add_paragraph(
            "Kalkulation offen: Die technische Planung, der Leistungsumfang und die "
            "Preisfreigabe sind noch nicht vollständig. Der Gesamtpreis wird nach "
            "Abschluss dieser Prüfung ausgewiesen."
        )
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


def create_technical_docx(
    process: dict,
    sections: dict[str, dict],
    output: Path,
    solution_plans: list[dict] | None = None,
    calculation: dict | None = None,
    technical_description: dict | None = None,
) -> None:
    calculation = calculation or {}
    document = Document()
    document.add_heading(f"Technische Beschreibung – {process['project_name']}", 0)
    document.add_paragraph(f"Kunde: {process['customer']} | Angebot: {process['offer_number']}")
    if not calculation.get('approved'):
        document.add_paragraph("Technischer Entwurf")
    document.add_paragraph(
        "Die Beschreibung erläutert die angebotene technische Ausführung und den zugehörigen Lieferumfang."
    )
    document.add_heading("Technische Ausführung", level=1)
    if technical_description and technical_description.get('mode') == 'LiteLLM' and technical_description.get('paragraphs'):
        for paragraph in technical_description['paragraphs']:
            document.add_paragraph(paragraph)
    else:
        _add_technical_content(document, sections["material"]["content"])
        for plan in solution_plans or []:
            if plan.get('concept'):
                document.add_heading(plan['name'], level=1)
                document.add_paragraph(plan['concept'])
    document.save(output)


def create_bom_xlsx(
    process: dict,
    items: list[dict],
    output: Path,
    calculation: dict | None = None,
    cost_lines: list[dict] | None = None,
) -> None:
    _create_structured_xlsx(process, items, output, calculation or {}, cost_lines)


def _source_text(value: object) -> str:
    if isinstance(value, (list, tuple)):
        return "\n".join(str(item) for item in value)
    return str(value or '')


def _line_reviewed(line: dict) -> bool:
    value = line.get('reviewed')
    return value is True or (type(value) is int and value == 1)


def _append_export_row(sheet, values: list | tuple) -> None:
    sheet.append(values)
    # Imported descriptions and source values are text, including leading '='.
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = 's'


def _style_export_sheet(
    sheet, widths: dict[str, int], number_columns: tuple[int, ...] = (),
    number_format: str = '#,##0.00', *, numeric_only: bool = False,
) -> None:
    sheet.freeze_panes = 'A2'
    for cell in sheet[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='31546D')
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width
    for row in sheet.iter_rows(min_row=2):
        for column in number_columns:
            cell = row[column - 1]
            if not numeric_only or isinstance(cell.value, (int, float)):
                cell.number_format = number_format


def _export_number(value: object) -> float | None:
    return float(value) if value is not None else None


def _structured_amount(line: dict) -> object:
    # The calculator already applied price quantities, exchange rates and rounding.
    return line.get('line_total') if line.get('line_total') is not None else line.get('amount')


def _flatten_source_cells(value: object, path: str = '') -> list[tuple[str, str]]:
    if isinstance(value, dict):
        return [
            result for key, item in value.items()
            for result in _flatten_source_cells(item, f'{path} / {key}'.strip(' /'))
        ]
    if isinstance(value, (list, tuple)):
        return [result for item in value for result in _flatten_source_cells(item, path)]
    return [(path, str(value))] if value is not None and value != '' else []


def _structured_source_text(value: object) -> str:
    return '\n'.join(dict.fromkeys(source for _, source in _flatten_source_cells(value)))


def _create_structured_xlsx(
    process: dict,
    fallback_items: list[dict],
    output: Path,
    calculation: dict,
    cost_lines: list[dict] | None,
) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Materialvorschlag'
    items = calculation.get('material_items', fallback_items)
    services = calculation.get('cost_lines', []) if cost_lines is None else cost_lines
    status = 'Fachlich freigegeben' if calculation.get('approved') and _calculation_complete(calculation) else 'Entwurf – fachliche Freigabe ausstehend'
    _append_export_row(sheet, [
        'Pos.', 'Kategorie', 'Material / Leistung', 'Menge', 'Einheit', 'Einzelpreis',
        'Gesamtpreis', 'Währung', 'Preisquelle', 'Anforderungsquelle', 'Freigabestatus',
        'Preismenge', 'Katalogpreis', 'Preiswährung', 'Umrechnungskurs', 'Artikelkennung',
    ])
    for index, item in enumerate(items, 1):
        _append_export_row(sheet, [
            item.get('position', index * 10), item.get('category', 'Material'), item.get('description', ''),
            _export_number(item.get('quantity')), item.get('unit', ''), _export_number(item.get('unit_price')),
            _export_number(_structured_amount(item)), calculation.get('currency') or process['currency'],
            _structured_source_text(item.get('price_source') or item.get('sources') or item.get('source_cells')),
            _source_text(item.get('source_locator') or item.get('requirement_sources')), status,
            _export_number(item.get('price_quantity')),
            _export_number(item.get('original_price') if item.get('original_price') is not None else item.get('catalog_price')),
            item.get('original_currency') or item.get('price_currency') or item.get('currency', ''),
            _export_number(item.get('exchange_rate')), item.get('article_id') or item.get('code', ''),
        ])
    _style_export_sheet(sheet, {'A': 8, 'B': 18, 'C': 60, 'D': 12, 'E': 12, 'F': 16, 'G': 16, 'H': 12, 'I': 50, 'J': 45, 'K': 42, 'L': 14, 'M': 16, 'N': 14, 'O': 18, 'P': 22}, (4, 6, 7, 12, 13, 15), '#,##0.00######')

    metadata = workbook.create_sheet('Kopfdaten')
    for row in (
        ('Kunde', process['customer']), ('Projekt', process['project_name']),
        ('Angebotsnummer', process['offer_number']), ('Währung', process['currency']),
        ('Kalkulationsstand', status), ('Kalkulationsmodus', 'Strukturierte Kalkulationsgrundlagen'),
        ('Kalkulationsstichtag', calculation.get('calculation_date') or calculation.get('pricing_date') or calculation.get('as_of', '')),
        ('Kalkulationsprofil', calculation.get('profile_id', '')),
        ('Baugruppen und Mengen', _source_text(calculation.get('assembly_quantities') or calculation.get('assembly_id', ''))),
    ):
        _append_export_row(metadata, row)
    metadata.column_dimensions['A'].width = 28
    metadata.column_dimensions['B'].width = 70

    _add_cost_lines_sheet(workbook, process, services)
    labor = workbook['Arbeitspakete']
    labor.cell(1, 12, 'Gesamtpreis')
    for row_index, line in enumerate(services, 2):
        labor.cell(row_index, 12, _export_number(_structured_amount(line)))
    for row in labor:
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = 's'
    labor.column_dimensions['L'].width = 18
    _style_export_sheet(labor, {}, (12,))

    _add_structured_calculation_sheet(workbook, process, calculation)
    _add_structured_sources_sheet(workbook, calculation, items, services)
    workbook.save(output)


def _add_structured_calculation_sheet(workbook: Workbook, process: dict, calculation: dict) -> None:
    sheet = workbook.create_sheet('Kalkulation')
    currency = calculation.get('currency') or process['currency']
    complete = _calculation_complete(calculation)
    approved = complete and bool(calculation.get('approved'))
    _append_export_row(sheet, ['Kostenbestandteil', 'Betrag', 'Währung'])
    _append_export_row(sheet, ['Kalkulationsstand', 'Fachlich freigegeben' if approved else 'Entwurf – fachliche Freigabe ausstehend'])
    for key, label in (
        ('material_cost', 'Materialeinzelkosten'), ('external_cost', 'Fremdleistungen'),
        ('labor_cost', 'Arbeitsleistungen'), ('other_cost', 'Weitere Einzelkosten'),
        ('direct_cost', 'Einzelkosten gesamt'), ('cost_rule_total', 'Kostenregeln gesamt'),
        ('subtotal', 'Gesamtkosten vor Verkaufsregeln'), ('sales_rule_total', 'Verkaufsregeln gesamt'),
    ):
        if calculation.get(key) is not None:
            _append_export_row(sheet, [label, _export_number(calculation[key]), currency])
    _append_export_row(sheet, ['Verkaufspreis netto', _export_number(calculation['sales_price']) if complete else 'Kalkulation offen', currency])
    _append_export_row(sheet, ['Freigabestatus', 'Freigegeben' if approved else 'Offen'])
    for reason in calculation.get('missing', []):
        _append_export_row(sheet, ['Fehlende Grundlage', _source_text(reason)])
    for warning in calculation.get('warnings', []):
        _append_export_row(sheet, ['Hinweis / Annahme', _source_text(warning)])
    _style_export_sheet(sheet, {'A': 40, 'B': 85, 'C': 14}, (2,), numeric_only=True)

    rules_sheet = workbook.create_sheet('Kalkulationsregeln')
    _append_export_row(rules_sheet, ['Phase', 'Kennung', 'Regel', 'Bezugsbasis', 'Satz', 'Betrag', 'Währung', 'Quellen', 'Bezugsbasis-Code', 'Richtung', 'Reihenfolge', 'Zwischensumme nach Regel'])
    for rule in calculation.get('rules', []):
        _append_export_row(rules_sheet, [
            rule.get('phase', ''), rule.get('rule_id') or rule.get('code', ''), rule.get('description') or rule.get('label', ''),
            _export_number(rule.get('basis') if rule.get('basis') is not None else rule.get('base')), _export_number(rule.get('rate')),
            _export_number(rule.get('amount')), currency,
            _structured_source_text(rule.get('sources') or rule.get('source_cells')),
            rule.get('basis_code', ''), rule.get('direction', ''), rule.get('sequence'), _export_number(rule.get('total_after')),
        ])
    _style_export_sheet(rules_sheet, {'A': 18, 'B': 24, 'C': 55, 'D': 18, 'E': 16, 'F': 18, 'G': 14, 'H': 85, 'I': 32, 'J': 20, 'K': 16, 'L': 28}, (4, 6, 12), '#,##0.00######')
    for row in range(2, rules_sheet.max_row + 1):
        rules_sheet.cell(row, 5).number_format = '0.00%'


def _add_structured_sources_sheet(workbook: Workbook, calculation: dict, items: list[dict], services: list[dict]) -> None:
    sheet = workbook.create_sheet('Quellennachweise')
    _append_export_row(sheet, ['Bezug', 'Datenfeld / Herleitung', 'Quellenangabe'])

    def add_sources(scope: str, value: object) -> None:
        if not value:
            return
        for path, source in _flatten_source_cells(value):
            _append_export_row(sheet, [scope, path, source])

    add_sources('Kalkulationsgrundlage', calculation.get('source_cells'))
    for index, item in enumerate(items, 1):
        add_sources(f"Material {item.get('code') or item.get('article_id') or index}", item.get('source_cells') or item.get('sources') or item.get('price_source'))
    for index, line in enumerate(services, 1):
        add_sources(f"Leistung {line.get('code') or index}", line.get('source_cells') or line.get('sources') or line.get('source_locator'))
    for index, rule in enumerate(calculation.get('rules', []), 1):
        add_sources(f"Regel {rule.get('rule_id') or rule.get('code') or index}", rule.get('source_cells') or rule.get('sources'))
    _style_export_sheet(sheet, {'A': 32, 'B': 45, 'C': 110})


def _add_cost_lines_sheet(workbook: Workbook, process: dict, cost_lines: list[dict]) -> None:
    sheet = workbook.create_sheet("Arbeitspakete")
    sheet.append([
        "Kennung", "Art", "Leistung / Position", "Menge", "Einheit", "Einzelpreis / Satz",
        "Währung", "Preisquelle", "Anforderungsquellen", "Annahme / Klärung", "Geprüft",
    ])
    for line in cost_lines:
        price = line.get('unit_price')
        quantity = line.get('quantity')
        sheet.append([
            line.get('code', ''), line.get('kind', ''), line.get('description', ''),
            float(quantity) if quantity is not None else None, line.get('unit', ''),
            float(price) if price is not None else None,
            line.get('currency') or line.get('price_currency') or process['currency'],
            _source_text(line.get('source') or line.get('source_locator')),
            _source_text(line.get('requirement_sources')),
            _source_text(line.get('assumption')),
            "Ja" if _line_reviewed(line) else "Nein",
        ])
    _style_export_sheet(sheet, {'A': 20, 'B': 18, 'C': 60, 'D': 12, 'E': 12, 'F': 20, 'G': 12, 'H': 45, 'I': 45, 'J': 60, 'K': 12}, (4, 6))
