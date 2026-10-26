from copy import deepcopy
from decimal import Decimal

import pytest
from docx import Document
from openpyxl import load_workbook

from app.documents.generation import create_bom_xlsx, create_offer_docx, create_technical_docx


@pytest.fixture
def quote():
    process = dict(customer='Testkunde', project_name='Spannvorrichtung', offer_number='ANG-1', currency='EUR', requested_delivery='')
    sections = {
        'material': dict(title='Material', content='Eine pneumatisch betätigte Spannvorrichtung.'),
        'commercial': dict(title='Kaufmännische Bedingungen', content='Lieferung nach Vereinbarung.'),
        'customer': dict(title='Kundenbeistellungen', content='Arbeitstisch und Druckluftanschluss bauseits.'),
    }
    items = []
    for index, (name, quantity, price) in enumerate((
        ('Grundplatte', '1', '150'), ('Pneumatikspanner', '2', '120'),
        ('Ventil', '1', '90'), ('Schlauch', '1', '60'), ('Kleinteile', '1', '40'),
    ), 1):
        items.append(dict(
            position=index, article_id=f'ART-{index}', description=name, category='Material',
            quantity=Decimal(quantity), unit='STK', unit_price=Decimal(price),
            currency='EUR', price_currency='EUR', original_currency='EUR', original_price=Decimal(price),
            price_quantity=Decimal('1'), exchange_rate=Decimal('1'),
            amount=Decimal(quantity) * Decimal(price), line_total=Decimal(quantity) * Decimal(price),
            price_source=f'Material.xlsx, Materialpreise!F{index + 1}', source_locator='Spezifikation.xlsx, Lieferpositionen!D2',
            source_cells={'article': {'artikel_id': f'Material.xlsx, Artikel!A{index + 1}'},
                          'price': {'preis_netto': f'Material.xlsx, Materialpreise!F{index + 1}'},
                          'quantity': ['Spezifikation.xlsx, Lieferpositionen!D2']}, reviewed=False,
        ))
    services = [dict(
        code=code, kind='labor', description=name, quantity=Decimal(hours), unit='H', unit_price=Decimal(rate),
        currency='EUR', amount=Decimal(hours) * Decimal(rate), line_total=Decimal(hours) * Decimal(rate),
        source_locator='Kalkulation.xlsx, Stundensaetze!E2', reviewed=False,
        assumption='VERBINDLICH, projektspezifischer Stundenstandard',
        source_cells={'rate': {'satz_netto': 'Kalkulation.xlsx, Stundensaetze!E2'},
                      'standard': {'stunden': 'Kalkulation.xlsx, Aufwandsstandards!D2'}},
    ) for code, name, hours, rate in (
        ('KON', 'Mechanische Konstruktion', '4', '75'),
        ('MON', 'Montage', '6', '60'), ('PRF', 'Prüfung', '2', '80'),
    )]
    rules = [dict(
        phase=phase, rule_id=code, description=name, basis_code=basis_code,
        basis=Decimal(basis), rate=Decimal(rate), direction='ZUSCHLAG',
        amount=Decimal(amount), line_total=Decimal(amount), total_after=Decimal(total), sequence=index,
        currency='EUR', source_cells={'rule': {'satz': f'Kalkulation.xlsx, Zuschlaege!F{index + 1}'},
                                    'basis': ['Material.xlsx, Materialpreise!F2']},
    ) for index, (phase, code, name, basis_code, basis, rate, amount, total) in enumerate((
        ('KOSTEN', 'MGK', 'Materialgemeinkosten', 'MATERIAL_DIREKT', '580', '.10', '58', '1458'),
        ('VERKAUF', 'VK', 'Verkaufsaufschlag', 'KOSTEN_VOR_VERKAUF', '1458', '.20', '291.60', '1749.60'),
    ), 1)]
    calculation = dict(
        mode='structured', complete=True, approved=False, missing=[], warnings=[], currency='EUR',
        sales_price=Decimal('1749.60'), material_cost=Decimal('580'), labor_cost=Decimal('820'),
        external_cost=Decimal('0'), other_cost=Decimal('0'), direct_cost=Decimal('1400'),
        cost_rule_total=Decimal('58'), subtotal=Decimal('1458'), sales_rule_total=Decimal('291.60'),
        material_items=items, cost_lines=services, rules=rules,
        source_cells=['Material.xlsx, Materialpreise!F2', 'Kalkulation.xlsx, Zuschlaege!F3'],
        profile_id='STANDARD', calculation_date='2026-10-14', assembly_quantities={'BG-1': Decimal('1')},
    )
    plans = [dict(name='Spannvorrichtung', concept='Pneumatische Spanner auf Grundplatte mit Handventil.', reviewed=False)]
    return process, sections, calculation, plans


def document_text(path):
    document = Document(path)
    return '\n'.join(paragraph.text for paragraph in document.paragraphs) + '\n' + '\n'.join(
        cell.text for table in document.tables for row in table.rows for cell in row.cells
    )


def test_structured_offer_shows_computed_draft_scope_without_internal_costs(tmp_path, quote):
    process, sections, calculation, plans = quote
    output = tmp_path / 'angebot.docx'

    create_offer_docx(process, sections, output, calculation=calculation, solution_plans=plans)

    text = document_text(output)
    assert 'Gesamtpreis netto: 1.749,60 EUR' in text
    assert 'Kalkulationsentwurf – fachliche Freigabe ausstehend' in text
    assert '2 STK Pneumatikspanner' in text
    assert all(service['description'] in text for service in calculation['cost_lines'])
    assert plans[0]['concept'] in text
    assert 'Materialgemeinkosten' not in text
    assert 'Verkaufsaufschlag' not in text
    assert 'Kalkulation.xlsx' not in text
    assert '75,00' not in text


def test_approved_structured_offer_replaces_template_price_without_draft_notice(tmp_path, quote):
    process, sections, calculation, plans = quote
    calculation['approved'] = True
    template = tmp_path / 'template.docx'
    document = Document()
    document.add_paragraph('Angebot: {{ANGEBOTSNUMMER}}; Preis: {{GESAMTBETRAG}}')
    document.save(template)
    output = tmp_path / 'angebot.docx'

    create_offer_docx(process, sections, output, template, calculation=calculation, solution_plans=plans)

    text = document_text(output)
    assert 'Angebot: ANG-1; Preis: 1.749,60 EUR' in text
    assert 'fachliche Freigabe ausstehend' not in text
    assert plans[0]['concept'] in text


def test_missing_structured_inputs_block_stale_price_in_offer_and_workbook(tmp_path, quote):
    process, sections, calculation, _ = quote
    # Defensive export: a stale complete flag and cached price cannot override missing inputs.
    calculation['missing'] = ['Kein eindeutiger Lieferantenpreis.']
    offer = tmp_path / 'angebot.docx'
    workbook_path = tmp_path / 'kalkulation.xlsx'

    create_offer_docx(process, sections, offer, calculation=calculation)
    create_bom_xlsx(process, [], workbook_path, calculation)

    text = document_text(offer)
    assert 'Kalkulation offen' in text
    assert '1.749,60' not in text
    workbook = load_workbook(workbook_path)
    rows = list(workbook['Kalkulation'].values)
    assert ('Verkaufspreis netto', 'Kalkulation offen', 'EUR') in rows
    assert ('Fehlende Grundlage', 'Kein eindeutiger Lieferantenpreis.', None) in rows


def test_empty_structured_quote_never_derives_a_price_from_old_material_rows(tmp_path, quote):
    process, sections, old_calculation, _ = quote
    empty = {'mode': 'structured', 'complete': False, 'material_items': [], 'cost_lines': [], 'rules': []}
    old_items = old_calculation['material_items']
    offer = tmp_path / 'angebot.docx'
    workbook_path = tmp_path / 'kalkulation.xlsx'

    create_offer_docx(process, sections, offer, items=old_items, calculation=empty)
    create_bom_xlsx(process, old_items, workbook_path, empty)

    text = document_text(offer)
    assert 'Gesamtbetrag netto: Kalkulation offen' in text
    assert '580,00' not in text
    assert '1.749,60' not in text
    workbook = load_workbook(workbook_path)
    assert workbook['Materialvorschlag'].max_row == 1
    assert workbook['Arbeitspakete'].max_row == 1
    assert ('Verkaufspreis netto', 'Kalkulation offen', 'EUR') in list(workbook['Kalkulation'].values)
    assert len(workbook.sheetnames) == 6


def test_structured_technical_draft_includes_selected_concept_with_draft_notice(tmp_path, quote):
    process, sections, calculation, plans = quote
    output = tmp_path / 'technik.docx'

    create_technical_docx(process, sections, output, solution_plans=plans, calculation=calculation)

    text = document_text(output)
    assert 'Technischer Entwurf' in text
    assert 'Kalkulationsentwurf' not in text
    assert 'fachliche Freigabe' not in text
    assert plans[0]['concept'] in text
    assert 'freigegebenen technischen' not in text


def test_structured_workbook_exports_cost_markup_rules_and_cell_provenance(tmp_path, quote):
    process, _, calculation, _ = quote
    output = tmp_path / 'kalkulation.xlsx'

    create_bom_xlsx(process, [], output, calculation)

    workbook = load_workbook(output)
    assert set(workbook.sheetnames) == {'Materialvorschlag', 'Kopfdaten', 'Arbeitspakete', 'Kalkulation', 'Kalkulationsregeln', 'Quellennachweise'}
    assert workbook['Materialvorschlag'].max_row == 6
    assert workbook['Arbeitspakete'].max_row == 4
    breakdown = {row[0]: row[1] for row in workbook['Kalkulation'].iter_rows(min_row=2, values_only=True)}
    assert breakdown['Materialeinzelkosten'] == 580
    assert breakdown['Arbeitsleistungen'] == 820
    assert breakdown['Kostenregeln gesamt'] == 58
    assert breakdown['Gesamtkosten vor Verkaufsregeln'] == 1458
    assert breakdown['Verkaufsregeln gesamt'] == 291.6
    assert breakdown['Verkaufspreis netto'] == 1749.6
    assert breakdown['Freigabestatus'] == 'Offen'
    assert 'Deckungsbeitrag' not in breakdown
    rules = workbook['Kalkulationsregeln']
    assert list(rules.values)[2][:7] == ('VERKAUF', 'VK', 'Verkaufsaufschlag', 1458, .2, 291.6, 'EUR')
    assert rules.cell(3, 5).number_format == '0.00%'
    assert rules.cell(3, 9).value == 'KOSTEN_VOR_VERKAUF'
    assert rules.cell(3, 12).value == 1749.6
    sources = list(workbook['Quellennachweise'].values)
    assert ('Regel VK', 'rule / satz', 'Kalkulation.xlsx, Zuschlaege!F3') in sources
    assert ('Leistung KON', 'standard / stunden', 'Kalkulation.xlsx, Aufwandsstandards!D2') in sources
    metadata = dict(workbook['Kopfdaten'].values)
    assert metadata['Kalkulationsstichtag'] == '2026-10-14'


def test_structured_workbook_preserves_calculator_rounding_price_quantity_and_fx(tmp_path, quote):
    process, _, calculation, _ = quote
    item = deepcopy(calculation['material_items'][0])
    item.update(quantity=Decimal('3'), unit_price=Decimal('5.185185185185185185'),
                original_price=Decimal('14'), original_currency='USD', price_quantity=Decimal('3'),
                exchange_rate=Decimal('1.111111111111111111'), amount=Decimal('15.56'), line_total=Decimal('15.56'))
    calculation['material_items'] = [item]
    output = tmp_path / 'kalkulation.xlsx'

    create_bom_xlsx(process, [], output, calculation)

    sheet = load_workbook(output)['Materialvorschlag']
    assert sheet.cell(2, 7).value == 15.56
    assert sheet.cell(2, 7).value != sheet.cell(2, 4).value * sheet.cell(2, 6).value
    assert sheet.cell(2, 12).value == 3
    assert sheet.cell(2, 13).value == 14
    assert sheet.cell(2, 14).value == 'USD'
    assert sheet.cell(2, 15).value == pytest.approx(1.1111111111)


def test_structured_audit_keeps_document_text_as_text_in_excel(tmp_path, quote):
    process, _, calculation, _ = quote
    calculation['warnings'] = ['=1+1']
    calculation['source_cells'] = ['=HYPERLINK("https://example.invalid")']
    output = tmp_path / 'kalkulation.xlsx'

    create_bom_xlsx(process, [], output, calculation)

    workbook = load_workbook(output)
    warning = next(cell for row in workbook['Kalkulation'] for cell in row if cell.value == '=1+1')
    assert warning.data_type == 's'
    assert workbook['Quellennachweise'].cell(2, 3).data_type == 's'
