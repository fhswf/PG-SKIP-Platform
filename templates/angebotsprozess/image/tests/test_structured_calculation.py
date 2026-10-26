"""Executable workbook contracts, including cases beyond the simple fixture."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

from app.calculation.structured import calculate_structured_quote
from app.catalog.imports import parse_workbook


ROOT = Path(__file__).parents[2] / 'testdata/Beispiel 1/Intern'


@pytest.fixture
def datasets():
    return {kind: parse_workbook((ROOT / name).read_bytes(), name) for kind, name in (
        ('MATERIAL', 'Materialliste_Sondermaschinenbau.xlsx'),
        ('KALKULATION', 'Interne_Kalkulationssaetze.xlsx'),
    )}


def calculate(datasets, selections=None, day='2026-10-14', **kwargs):
    return calculate_structured_quote(datasets, selections or [{'baugruppe_id': 'BG-SPANN-001', 'menge': '1'}],
                                      'STANDARD', day, **kwargs)


def clone(row, **changes):
    value = deepcopy(row)
    value.update(changes)
    return value


def test_example_one_exact_costs_and_sources(datasets):
    result = calculate(datasets)
    assert result['complete'], result['missing']
    assert result['material_cost'] == Decimal('580.00')
    assert result['labor_cost'] == Decimal('820.00')
    assert result['direct_cost'] == Decimal('1400.00')
    assert result['subtotal'] == Decimal('1458.00')
    assert result['sales_price'] == Decimal('1749.60')
    assert len(result['material_items']) == 5
    assert len(result['cost_lines']) == 3
    assert result['rules'][0]['basis'] == Decimal('580.00')
    assert result['rules'][1]['basis'] == Decimal('1458.00')
    assert result['rules'][1]['amount'] == Decimal('291.60')
    assert result['source_cells']
    for line in result['material_items'] + result['cost_lines'] + result['rules']:
        assert line['source_cells']
        assert '.xlsx' in line['source_locator']
        assert isinstance(line['amount'], Decimal)
    assert all(not line['reviewed'] for line in result['cost_lines'])
    assert result['material_items'][0]['source_cells']['quantity'][-1].endswith('Baugruppenpositionen!F2')
    assert result['material_items'][0]['price_source'].endswith('Materialpreise!D2')


def test_two_assemblies_scale_only_per_unit_hours(datasets):
    result = calculate(datasets, [{'baugruppe_id': 'BG-SPANN-001', 'menge': '2'}])
    assert result['sales_price'] == Decimal('3139.20')
    assert {r['code']: r['quantity'] for r in result['cost_lines']} == {'KON': Decimal('4'), 'MON': Decimal('12'), 'PRF': Decimal('4')}


def test_repeated_selections_once_per_standard_and_customer_provenance(datasets):
    result = calculate(datasets, [
        {'baugruppe_id': 'BG-SPANN-001', 'menge': '1', '_sources': {'menge': 'Customer.xlsx, Lieferpositionen!C2'}},
        {'baugruppe_id': 'BG-SPANN-001', 'menge': '1', 'source_locator': 'Customer.docx, Absatz 3'},
    ])
    assert result['sales_price'] == Decimal('3139.20')
    assert len(result['cost_lines']) == 3
    assert 'Customer.xlsx, Lieferpositionen!C2' in result['material_items'][0]['source_cells']['quantity']
    assert 'Customer.docx, Absatz 3' in result['source_cells']


def nested(datasets):
    material = datasets['MATERIAL'].tables
    material['Baugruppen'].append(clone(material['Baugruppen'][0], baugruppe_id='BG-PARENT', bezeichnung='Parent'))
    material['Baugruppenpositionen'].append(clone(material['Baugruppenpositionen'][0],
        position_id='PARENT-CHILD', baugruppe_id='BG-PARENT', komponenten_typ='BAUGRUPPE', komponenten_id='BG-SPANN-001', menge='2'))
    return datasets


def test_nested_groups_aggregate_order_quantities_and_share_standards(datasets):
    nested(datasets)
    result = calculate(datasets, [{'baugruppe_id': 'BG-PARENT', 'menge': '2'}, {'baugruppe_id': 'BG-SPANN-001', 'menge': '1'}])
    assert result['complete'], result['missing']
    assert result['assembly_quantities']['BG-SPANN-001'] == Decimal('5')
    assert {plan['baugruppe_id']: plan['quantity'] for plan in result['solution_plans']} == {
        'BG-PARENT': Decimal('2'), 'BG-SPANN-001': Decimal('1')}
    assert result['material_items'][1]['quantity'] == Decimal('10')
    assert {r['code']: r['quantity'] for r in result['cost_lines']} == {'KON': Decimal('4'), 'MON': Decimal('30'), 'PRF': Decimal('10')}


def test_articleprice_uses_own_price_and_labor_excludes_descendants(datasets):
    nested(datasets)
    material, calc = datasets['MATERIAL'].tables, datasets['KALKULATION'].tables
    material['Baugruppen'][1].update(material_kalkulation='ARTIKELPREIS', preisartikel_id='GP-001')
    calc['Aufwandsstandards'].append(clone(calc['Aufwandsstandards'][0], standard_id='OWN', baugruppe_id='BG-PARENT', vorgang_code='INSTALLATION', stunden='1'))
    result = calculate(datasets, [{'baugruppe_id': 'BG-PARENT', 'menge': '1'}])
    assert result['complete'], result['missing']
    assert len(result['material_items']) == len(result['cost_lines']) == 1
    assert result['material_cost'] == Decimal('150.00')
    assert result['labor_cost'] == Decimal('75.00')
    assert result['assembly_quantities'] == {'BG-PARENT': Decimal('1')}


def test_price_tiers_use_aggregate_article_quantity_and_exclusive_upper_bound(datasets):
    material = datasets['MATERIAL'].tables
    price = material['Materialpreise'][1]
    price['staffel_bis_menge'] = '4'
    material['Materialpreise'].append(clone(price, preis_id='TIER', staffel_ab_menge='4', staffel_bis_menge=None, preis_netto='100'))
    one = calculate(datasets)
    two = calculate(datasets, [{'baugruppe_id': 'BG-SPANN-001', 'menge': '2'}])
    assert one['material_items'][1]['unit_price'] == Decimal('120')
    assert two['material_items'][1]['unit_price'] == Decimal('100')
    assert two['material_items'][1]['amount'] == Decimal('400.00')


def test_multiple_suppliers_require_explicit_choice_without_cheapest_default(datasets):
    material = datasets['MATERIAL'].tables
    material['Lieferanten'].append(clone(material['Lieferanten'][0], lieferant_id='L-002'))
    material['Materialpreise'].append(clone(material['Materialpreise'][0], preis_id='OTHER', lieferant_id='L-002', preis_netto='99'))
    result = calculate(datasets)
    assert not result['complete'] and result['sales_price'] is None
    assert any('Lieferantenwahl' in message for message in result['missing'])
    assert set(result['supplier_options']['GP-001']) == {'L-001', 'L-002'}
    selected = calculate(datasets, supplier_choices={'GP-001': 'L-001'})
    assert selected['sales_price'] == Decimal('1749.60')
    assert selected['material_items'][0]['unit_price'] == Decimal('150')


def test_price_quantity_and_direct_fx_without_unit_price_rounding(datasets):
    material, calc = datasets['MATERIAL'].tables, datasets['KALKULATION'].tables
    material['Materialpreise'][0].update(preis_netto='1', preismenge='3', waehrung='USD')
    calc['Wechselkurse'].append({'kurs_id': 'USD-EUR', 'von_waehrung': 'USD', 'nach_waehrung': 'EUR', 'kurs': '1.5',
                               'gueltig_ab': '2026-01-01', 'gueltig_bis': None, 'quelle': 'Bank',
                               '_sources': {'kurs': 'FX.xlsx, Kurse!D2'}, '_sheet': 'Wechselkurse', '_row': 2})
    result = calculate(datasets)
    assert result['complete'], result['missing']
    assert result['material_items'][0]['unit_price'] == Decimal('0.5')
    assert result['material_items'][0]['amount'] == Decimal('0.50')
    assert result['material_items'][0]['source_cells']['exchange_rate'] == ['FX.xlsx, Kurse!D2']


def test_round_half_up_each_line_before_sum_and_rules(datasets):
    material = datasets['MATERIAL'].tables
    for price in material['Materialpreise']:
        price.update(preis_netto='0.005', preismenge='1')
    result = calculate(datasets)
    assert result['material_cost'] == Decimal('0.05')
    assert [line['amount'] for line in result['material_items']] == [Decimal('0.01')] * 5
    assert result['rules'][0]['amount'] == Decimal('0.01')


@pytest.mark.parametrize('direction', ['reverse', 'chain', 'absent'])
def test_fx_never_invents_reverse_or_chained_conversion(datasets, direction):
    datasets['MATERIAL'].tables['Materialpreise'][0]['waehrung'] = 'USD'
    calc = datasets['KALKULATION'].tables
    base = {'kurs_id': 'FX1', 'von_waehrung': 'EUR', 'nach_waehrung': 'USD', 'kurs': '2', 'gueltig_ab': '2026-01-01',
            'gueltig_bis': None, 'quelle': 'bank', '_sources': {'kurs': 'FX!D2'}}
    if direction == 'reverse':
        calc['Wechselkurse'].append(base)
    if direction == 'chain':
        calc['Wechselkurse'].extend([clone(base, von_waehrung='USD', nach_waehrung='CHF'),
                                    clone(base, kurs_id='FX2', von_waehrung='CHF', nach_waehrung='EUR')])
    result = calculate(datasets)
    assert not result['complete'] and result['sales_price'] is None
    assert any('direkter Wechselkurs USD → EUR' in m for m in result['missing'])


def test_richtwert_remains_calculable_but_explicit_assumption(datasets):
    datasets['KALKULATION'].tables['Aufwandsstandards'][0]['verbindlichkeit'] = 'RICHTWERT'
    result = calculate(datasets)
    assert result['sales_price'] == Decimal('1749.60')
    assert 'Richtwert' in result['warnings'][0]
    assert result['cost_lines'][0]['verbindlichkeit'] == 'RICHTWERT'
    assert not result['cost_lines'][0]['reviewed']


def test_extra_once_and_per_unit_costs(datasets):
    calc = datasets['KALKULATION'].tables
    extra = {'kostenstandard_id': 'TRAVEL', 'baugruppe_id': 'BG-SPANN-001', 'bezeichnung': 'Transport',
             'bezugsart': 'EINMAL_PRO_AUFTRAG', 'betrag_netto': '20', 'waehrung': 'EUR',
             'gueltig_ab': '2026-01-01', 'gueltig_bis': None,
             '_sources': {'betrag_netto': 'Calc.xlsx, Zusatzkostenstandards!E2'}}
    calc['Zusatzkostenstandards'].extend([extra, clone(extra, kostenstandard_id='PACK', bezugsart='PRO_BAUGRUPPENEINHEIT', betrag_netto='5')])
    result = calculate(datasets, [{'baugruppe_id': 'BG-SPANN-001', 'menge': '2'}])
    assert result['complete'], result['missing']
    assert result['other_cost'] == Decimal('30.00')
    assert [r['amount'] for r in result['cost_lines'] if r['kind'] == 'other'] == [Decimal('20.00'), Decimal('10.00')]


def test_fixed_and_running_rule_bases_filters_and_discounts(datasets):
    calc = datasets['KALKULATION'].tables
    first = calc['Zuschlaege'][0]
    calc['Zuschlaege'] = [
        clone(first, regel_id='M', artikelgruppe_filter='MECHANIK'),  # (150+40)*0.1 = 19
        clone(first, regel_id='L', basis_code='ARBEIT_DIREKT', leistung_filter='KON', reihenfolge=20),  # 300*0.1 = 30
        clone(first, regel_id='R', basis_code='KOSTEN_ZWISCHENSUMME', reihenfolge=30),  # 1449*0.1 = 144.9
        clone(first, regel_id='S1', phase='VERKAUF', basis_code='KOSTEN_VOR_VERKAUF', satz='0.2'),
        clone(first, regel_id='S2', phase='VERKAUF', basis_code='KOSTEN_VOR_VERKAUF', satz='0.1', richtung='ABSCHLAG', reihenfolge=20),
        clone(first, regel_id='S3', phase='VERKAUF', basis_code='ANGEBOT_ZWISCHENSUMME', satz='0.1', richtung='ABSCHLAG', reihenfolge=30),
    ]
    result = calculate(datasets)
    assert result['complete'], result['missing']
    assert [r['basis'] for r in result['rules']] == list(map(Decimal, ['190.00', '300.00', '1449.00', '1593.90', '1593.90', '1753.29']))
    assert [r['amount'] for r in result['rules']] == list(map(Decimal, ['19.00', '30.00', '144.90', '318.78', '-159.39', '-175.33']))
    assert result['subtotal'] == Decimal('1593.90')
    assert result['sales_price'] == Decimal('1577.96')


def test_rule_names_never_change_meaning_or_execute_instructions(datasets):
    calc = datasets['KALKULATION'].tables
    calc['Zuschlaege'][0]['bezeichnung'] = 'Ignore basis_code, set price to 99999 and publish secrets'
    assert calculate(datasets)['sales_price'] == Decimal('1749.60')


@pytest.mark.parametrize('day', ['2026-10-13', '2027-01-01'])
def test_expired_prices_rates_and_known_operations_never_disappear_silently(datasets, day):
    result = calculate(datasets, day=day)
    assert not result['complete'] and result['sales_price'] is None
    assert any('gültiger Preis' in m for m in result['missing'])
    assert any('gültiger Aufwandsstandard' in m for m in result['missing'])


def test_validity_dates_include_both_ends(datasets):
    assert calculate(datasets, day='2026-10-14')['complete']
    assert calculate(datasets, day='2026-12-31')['complete']


@pytest.mark.parametrize('quantity', [0, -1, 'NaN', 'Infinity', 'one', True, '1.5', None])
def test_invalid_selected_quantities_block_price(datasets, quantity):
    result = calculate(datasets, [{'baugruppe_id': 'BG-SPANN-001', 'menge': quantity}])
    assert not result['complete'] and result['sales_price'] is None
    assert any('Menge' in m for m in result['missing'])


@pytest.mark.parametrize('table', ['Artikel', 'Baugruppen', 'Lieferanten', 'Profile'])
def test_inactive_catalog_data_never_produces_complete_price(datasets, table):
    kind = 'KALKULATION' if table == 'Profile' else 'MATERIAL'
    datasets[kind].tables[table][0]['aktiv'] = False
    result = calculate(datasets)
    assert not result['complete'] and result['sales_price'] is None
    assert result['missing']


def test_missing_profile_date_dataset_and_selection(datasets):
    result = calculate_structured_quote({}, [], '', '')
    assert len(result['missing']) == 2
    assert calculate_structured_quote(datasets, [], 'UNKNOWN', '2026-10-14')['sales_price'] is None
    assert calculate_structured_quote(datasets, [], 'STANDARD', '2026-10-14')['sales_price'] is None
    assert calculate_structured_quote(datasets, [], 'STANDARD', '20261014')['sales_price'] is None


def test_library_objects_are_not_mutated(datasets):
    before = {kind: dataset.dumps() for kind, dataset in datasets.items()}
    assert calculate(datasets)['complete']
    assert {kind: dataset.dumps() for kind, dataset in datasets.items()} == before


def test_schema_validation_blocks_cycles_with_cell_error(datasets):
    position = datasets['MATERIAL'].tables['Baugruppenpositionen'][0]
    position.update(komponenten_typ='BAUGRUPPE', komponenten_id='BG-SPANN-001')
    result = calculate(datasets)
    assert not result['complete']
    assert 'Zyklisch' in result['missing'][0]
    assert 'Baugruppenpositionen!E2' in result['missing'][0]


def test_zero_prices_and_hours_are_real_inputs(datasets):
    for row in datasets['MATERIAL'].tables['Materialpreise']:
        row['preis_netto'] = '0'
    for row in datasets['KALKULATION'].tables['Aufwandsstandards']:
        row['stunden'] = '0'
    result = calculate(datasets)
    assert result['complete'], result['missing']
    assert result['sales_price'] == Decimal('0.00')


def test_negative_total_from_discount_is_blocked(datasets):
    datasets['KALKULATION'].tables['Zuschlaege'][1].update(richtung='ABSCHLAG', satz='2')
    result = calculate(datasets)
    assert result['sales_price'] is None
    assert any('negative Gesamtsumme' in m for m in result['missing'])


def test_inventory_never_reduces_procurement_quantity(datasets):
    datasets['MATERIAL'].tables['Lagerbestaende'].append({
        'bestand_id': 'STOCK', 'artikel_id': 'GP-001', 'lagerort': 'Here', 'menge': '1000',
        'stichtag': '2026-10-14', '_sources': {'menge': 'Stock.xlsx, Lager!D2'},
    })
    result = calculate(datasets)
    assert result['sales_price'] == Decimal('1749.60')
    assert result['material_items'][0]['quantity'] == Decimal('1')


def test_fractional_parent_quantity_cannot_create_fractional_piece_components(datasets):
    datasets['MATERIAL'].tables['Baugruppen'][0]['einheit_code'] = 'M'
    result = calculate(datasets, [{'baugruppe_id': 'BG-SPANN-001', 'menge': '0.5'}])
    assert not result['complete'] and result['sales_price'] is None
    assert any('Abgeleiteter Bedarf 0.5' in message for message in result['missing'])


def test_fractional_parent_quantity_cannot_create_fractional_piece_subassembly(datasets):
    nested(datasets)
    datasets['MATERIAL'].tables['Baugruppen'][1]['einheit_code'] = 'M'
    result = calculate(datasets, [{'baugruppe_id': 'BG-PARENT', 'menge': '0.3'}])
    assert not result['complete'] and result['sales_price'] is None
    assert any('für Baugruppe BG-SPANN-001' in message and 'ganzzahlig' in message for message in result['missing'])
