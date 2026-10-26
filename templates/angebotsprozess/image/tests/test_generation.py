from decimal import Decimal

from docx import Document
from openpyxl import load_workbook

from app.documents.generation import classify_requirement, create_bom_xlsx, create_offer_docx, create_technical_docx, initial_sections
from app.documents.templates import SUPPORTED_PLACEHOLDERS, preview_docx


def requirement(text: str, category: str) -> dict:
    return {"requirement_text": text, "category": category, "source_locator": "Testquelle"}


def test_total_in_metadata_and_placeholder(tmp_path):
    process = dict(customer='Test', project_name='Zelle', offer_number='1234', currency='EUR', requested_delivery='')
    sections = {key: {'title': key, 'content': 'Text'} for key in ('material','commercial','customer')}
    items = [dict(position=10, description='Profil', quantity=3, unit='m', unit_price=15.9, price_currency='EUR')]
    calculation = dict(mode='structured', complete=True, sales_price=Decimal('47.70'), missing=[])
    template = tmp_path/'template.docx'
    output = tmp_path/'offer.docx'
    doc = Document()
    table = doc.add_table(rows=2,cols=2)
    table.cell(0,0).text='Angebotsnummer';table.cell(0,1).text='{{ANGEBOTSNUMMER}}'
    table.cell(1,0).text='Angebotswährung';table.cell(1,1).text='{{WAEHRUNG}}'
    doc.save(template)
    create_offer_docx(process,sections,output,template,items,calculation)
    result=Document(output)
    assert result.tables[0].cell(2,0).text=='Gesamtbetrag netto'
    assert result.tables[0].cell(2,1).text=='47,70 EUR'
    assert any('47,70 EUR' in p.text for p in result.paragraphs)
    assert len(result.tables) == 1
    assert 'Profil' not in '\n'.join(p.text for p in result.paragraphs)
    calculation.update(complete=False, sales_price=None)
    create_offer_docx(process,sections,output,template,items,calculation)
    assert Document(output).tables[0].cell(2,1).text=='Kalkulation offen'
    doc.add_paragraph('Gesamtbetrag netto: {{GESAMTBETRAG}}')
    doc.save(template)
    calculation.update(complete=True, sales_price=Decimal('47.70'))
    create_offer_docx(process,sections,output,template,items,calculation)
    result=Document(output)
    assert len(result.tables[0].rows)==2
    assert any(p.text=='Gesamtbetrag netto: 47,70 EUR' for p in result.paragraphs)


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
    template = tmp_path / "angebotsvorlage.docx"
    document = Document()
    document.add_paragraph('Kunde: ' + SUPPORTED_PLACEHOLDERS[0])
    document.add_paragraph('Projekt: ' + SUPPORTED_PLACEHOLDERS[1])
    metadata = document.add_table(rows=len(SUPPORTED_PLACEHOLDERS) - 2, cols=2)
    for row, title, placeholder in zip(
        metadata.rows,
        ('Angebotsnummer', 'Angebotswährung', 'Liefertermin', 'Gesamtbetrag netto'),
        SUPPORTED_PLACEHOLDERS[2:],
    ):
        row.cells[0].text = title
        row.cells[1].text = placeholder
    document.save(template)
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
    }, sections, output, template, calculation={'mode': 'structured', 'complete': False})

    generated = Document(output)
    text = "\n".join(paragraph.text for paragraph in generated.paragraphs)
    text += "\n" + "\n".join(cell.text for table in generated.tables for row in table.rows for cell in row.cells)
    assert "{{" not in text
    assert all(value in text for value in ("Muster GmbH", "Verpackungslinie", "ANG-42", "EUR", "2026-11-30"))
    assert generated.tables[0].cell(3, 1).text == 'Kalkulation offen'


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
        calculation={'mode': 'structured', 'complete': False},
    )

    document = Document(output)
    paragraphs = [paragraph for paragraph in document.paragraphs if paragraph.text.strip()]
    prose = next(paragraph for paragraph in paragraphs if "Die Steuerung" in paragraph.text)
    assert "Die Bedienoberfläche" in prose.text
    assert prose.style.name != "List Bullet"
    structured = next(paragraph for paragraph in paragraphs if "10 | S7-1515" in paragraph.text)
    assert structured.style.name == "List Bullet"


def test_technical_customer_docx_uses_written_prose_without_internal_or_duplicate_content(tmp_path):
    output = tmp_path / "technik.docx"
    paragraphs = [
        "Die angebotene Tisch-Spannvorrichtung fixiert das Gehäuse während der manuellen Montage.",
        "Die Grundplatte trägt zwei pneumatische Spannmodule. Beide werden über ein Handventil betätigt.",
        "Konstruktion, Montage und Funktionsprüfung beim Lieferanten sind enthalten.",
        "Der Kunde stellt Arbeitstisch und Druckluft bereit und holt die Vorrichtung ab. Es werden keine Alternativvarianten angeboten.",
    ]
    create_technical_docx(
        {"customer": "Muster GmbH", "project_name": "Spannvorrichtung", "offer_number": "ANG-42"},
        {"material": {"content": "LF-01 | Grundplatte | 1 | Stück | Interne Rohzeile"}},
        output,
        solution_plans=[{"name": "Doppelter Katalogtitel", "concept": "Doppelter Katalogtext."}],
        calculation={"mode": "structured", "approved": False},
        technical_description={"mode": "LiteLLM", "paragraphs": paragraphs, "warning": None},
    )
    document = Document(output)
    texts = [paragraph.text for paragraph in document.paragraphs]
    assert texts[-len(paragraphs):] == paragraphs
    assert "Technischer Entwurf" in texts
    assert all(word not in "\n".join(texts) for word in (
        "Kalkulationsentwurf", "Freigabe", "freigegeben", "fachlichen Prüfung", "LF-01", "Doppelter Katalog",
    ))
    assert all(paragraph.style.name != "List Bullet" for paragraph in document.paragraphs)


def _quote_inputs():
    process = dict(customer='Test', project_name='Zelle', offer_number='1234', currency='EUR', requested_delivery='')
    sections = {key: {'title': key, 'content': 'Freigegebene Anforderungen'} for key in ('material', 'commercial', 'customer')}
    items = [dict(position=10, category='Material', description='Profil', quantity=Decimal('2'), unit='m',
                  unit_price=Decimal('50'), line_total=Decimal('100'), price_currency='EUR',
                  source_locator='Spezifikation.xlsx, Lieferumfang!D2')]
    services = [dict(code='SPS', kind='labor', description='SPS-Programmierung', quantity=Decimal('2'), unit='h',
                     unit_price=Decimal('50'), line_total=Decimal('100'), currency='EUR',
                     source_locator='Kalkulation.xlsx, Stundensaetze!E2',
                     requirement_sources='Spezifikation.xlsx, Lieferumfang!D2',
                     assumption='Zwei Stunden gemäß Aufwandsstandard', reviewed=False,
                     source_cells={'rate': 'Kalkulation.xlsx, Stundensaetze!E2'})]
    calculation = dict(
        mode='structured', complete=True, approved=False, missing=[], material_items=items, cost_lines=services,
        currency='EUR', material_cost=Decimal('100'), labor_cost=Decimal('100'), direct_cost=Decimal('200'),
        subtotal=Decimal('200'), cost_rule_total=Decimal('0'), sales_rule_total=Decimal('50'), sales_price=Decimal('250'),
        rules=[dict(phase='VERKAUF', rule_id='VK', description='Verkaufsaufschlag', basis=Decimal('200'),
                    rate=Decimal('.25'), amount=Decimal('50'), total_after=Decimal('250'))],
    )
    return process, sections, items, services, calculation


def _document_text(output):
    document = Document(output)
    return '\n'.join(paragraph.text for paragraph in document.paragraphs) + '\n' + '\n'.join(
        cell.text for table in document.tables for row in table.rows for cell in row.cells
    )


def test_offer_uses_structured_price_with_services_and_sales_rule_including_placeholder(tmp_path):
    process, sections, items, services, calculation = _quote_inputs()
    template = tmp_path / 'template.docx'
    document = Document()
    document.add_paragraph('Gesamtbetrag: {{GESAMTBETRAG}}')
    document.save(template)
    output = tmp_path / 'offer.docx'

    create_offer_docx(process, sections, output, template, items, calculation, services)

    text = _document_text(output)
    assert 'Gesamtbetrag: 250,00 EUR' in text
    assert 'Gesamtpreis netto: 250,00 EUR' in text
    assert '100,00 EUR' not in text  # Material allein ist kein Verkaufspreis.
    assert 'SPS-Programmierung' in text
    assert 'Kalkulation.xlsx' not in text
    assert 'Deckungsbeitrag' not in text
    assert 'Zwei Stunden gemäß Aufwandsstandard' not in text
    assert 'umfasst nur die erfassten Positionen' not in text


def test_incomplete_quote_blocks_offer_amount_despite_priced_material(tmp_path):
    process, sections, items, services, calculation = _quote_inputs()
    calculation.update(complete=False, sales_price=None, missing=['Stundensatz nicht eindeutig zugeordnet.'])
    services[0]['unit_price'] = None
    output = tmp_path / 'offer.docx'

    create_offer_docx(process, sections, output, items=items, calculation=calculation, cost_lines=services)

    text = _document_text(output)
    assert 'Gesamtbetrag netto: Kalkulation offen' in text
    assert '100,00 EUR' not in text
    assert 'SPS-Programmierung' in text  # Der ausgewählte Lieferumfang bleibt auch bei fehlendem Satz sichtbar.
    assert 'Zieldeckungsbeitrag' not in text
    assert all(reason not in text for reason in calculation['missing'])


def test_internal_workbook_contains_service_rates_quote_breakdown_and_open_points(tmp_path):
    process, _, items, services, calculation = _quote_inputs()
    output = tmp_path / 'calculation.xlsx'

    create_bom_xlsx(process, items, output, calculation, services)

    workbook = load_workbook(output)
    assert {'Materialvorschlag', 'Kopfdaten', 'Arbeitspakete', 'Kalkulation', 'Kalkulationsregeln', 'Quellennachweise'} == set(workbook.sheetnames)
    labor = workbook['Arbeitspakete']
    assert labor.cell(2, 4).value == 2
    assert labor.cell(2, 6).value == 50
    assert labor.cell(2, 8).value == 'Kalkulation.xlsx, Stundensaetze!E2'
    assert labor.cell(2, 10).value == 'Zwei Stunden gemäß Aufwandsstandard'
    assert labor.cell(2, 12).value == 100
    breakdown = {row[0]: row[1] for row in workbook['Kalkulation'].iter_rows(min_row=2, values_only=True)}
    assert breakdown['Materialeinzelkosten'] == 100
    assert breakdown['Arbeitsleistungen'] == 100
    assert breakdown['Verkaufsregeln gesamt'] == 50
    assert breakdown['Verkaufspreis netto'] == 250

    calculation.update(complete=False, sales_price=None, missing=['Gültiger Stundensatz fehlt.'])
    services[0].update(unit_price=None, line_total=None)
    create_bom_xlsx(process, items, output, calculation, services)
    workbook = load_workbook(output)
    rows = list(workbook['Kalkulation'].values)
    assert ('Verkaufspreis netto', 'Kalkulation offen', 'EUR') in rows
    assert ('Fehlende Grundlage', calculation['missing'][0], None) in rows
    assert workbook['Arbeitspakete'].cell(2, 11).value == 'Nein'


def test_selected_structured_solution_concepts_appear_in_customer_documents(tmp_path):
    process, sections, items, services, calculation = _quote_inputs()
    plans = [
        dict(name='Spannvorrichtung', concept='Pneumatische Betätigung mit überwachten Endlagen.', reviewed=False),
        dict(name='Steuerung', concept=''),
    ]
    offer = tmp_path / 'offer.docx'
    technical = tmp_path / 'technical.docx'

    create_offer_docx(process, sections, offer, items=items, calculation=calculation, solution_plans=plans)
    create_technical_docx(process, sections, technical, solution_plans=plans, calculation=calculation)

    for output in (offer, technical):
        text = _document_text(output)
        assert 'Spannvorrichtung' in text
        assert 'Pneumatische Betätigung mit überwachten Endlagen.' in text
        assert 'Kameraprüfung' not in text
        assert 'Noch ungeprüfte Kameraausführung.' not in text
        assert 'Steuerung' not in text
