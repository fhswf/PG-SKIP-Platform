"""Workbook evidence is concise while the stored cell provenance is retained."""
from copy import deepcopy
from pathlib import Path

import pytest

from app.documents.sources import workbook_sources
from app.calculation.structured import calculate_structured_quote
from app.catalog.imports import parse_workbook


def test_cells_are_grouped_by_workbook_and_sheet():
    assert workbook_sources(
        'Material.xlsx, Materialpreise!D2; Material.xlsx, Materialpreise!A2; '
        'Material.xlsx, Baugruppenpositionen!F3; Kalkulation.xlsx, Aufwandsstandards!A2'
    ) == [
        'Material.xlsx · Materialpreise',
        'Material.xlsx · Baugruppenpositionen',
        'Kalkulation.xlsx · Aufwandsstandards',
    ]


def test_nested_sources_preserve_order_and_do_not_change_original_data():
    source = {'source_cells': {'quantity': ['Angebotsauswahl 1', 'Material.xlsx, Baugruppen!A2'],
                              'price': {'preis_netto': 'Material.xlsx, Materialpreise!$D$2'}}}
    original = deepcopy(source)
    assert workbook_sources(source) == ['Material.xlsx · Baugruppen', 'Material.xlsx · Materialpreise']
    assert source == original


def test_excel_filenames_with_commas_spaces_and_parentheses_and_quoted_sheets():
    assert workbook_sources(
        "'Preise, intern (2026).xlsx', 'Material Preise'!$D$20; "
        "Preise, intern (2026).xlsx, 'Jahr O''Brien'!A2"
    ) == ['Preise, intern (2026).xlsx · Material Preise', "Preise, intern (2026).xlsx · Jahr O'Brien"]


def test_extracted_customer_workbook_names_sheet_without_row_numbers():
    assert workbook_sources([
        'Technische Spezifikation.xlsx, Tabelle Randbedingungen, extrahierte Zeile 20',
        'Technische Spezifikation.xlsx, Tabellenblatt Lieferumfang, Zeile 8',
        'Technische Spezifikation.xlsx, ZEILE 20',
        'Technische Spezifikation.xlsx, Zeile 21',
    ]) == [
        'Technische Spezifikation.xlsx · Randbedingungen',
        'Technische Spezifikation.xlsx · Lieferumfang',
        'Technische Spezifikation.xlsx',
    ]


def test_filename_only_when_no_sheet_is_known_and_paths_are_shortened():
    assert workbook_sources([
        r'C:\Users\Pascal\Downloads\Material (2).xlsx, Artikel!A2',
        '/uploads/Rates.xlsm, Stunden!C2',
        'Material.xlsx',
        'Material.xlsx, Artikel GP-001',
    ]) == ['Material (2).xlsx · Artikel', 'Rates.xlsm · Stunden', 'Material.xlsx']


def test_case_insensitive_deduplication_preserves_first_spelling():
    assert workbook_sources(['Material.XLSX, Preise!D2', 'material.xlsx, preise!A3']) == [
        'Material.XLSX · Preise']


@pytest.mark.parametrize('value', [None, 42, '', {}, [], 'Angebotsauswahl 1',
                                        'Artikel ART-001', 'Preise.xlsx.exe',
                                        'Kunde.docx, Tabelle 2, Zeile 8',
                                        'Lastenheft.pdf, ZEILE 20',
                                        'Hinweise.txt, Zeile 2', '.xlsx'])
def test_non_workbook_sources_are_not_shown(value):
    assert workbook_sources(value) == []


def test_real_example_calculation_uses_only_workbook_and_sheet_labels():
    root = Path(__file__).parents[2] / 'testdata/Beispiel 1/Intern'
    datasets = {kind: parse_workbook((root / name).read_bytes(), name) for kind, name in (
        ('MATERIAL', 'Materialliste_Sondermaschinenbau.xlsx'),
        ('KALKULATION', 'Interne_Kalkulationssaetze.xlsx'),
    )}
    result = calculate_structured_quote(
        datasets, [{'baugruppe_id': 'BG-SPANN-001', 'menge': '1',
                    '_sources': {'quantity': 'Kundenanfrage.docx, Zeile 8'}}],
        'STANDARD', '2026-10-14')
    assert result['complete'], result['missing']
    labels = workbook_sources(result['source_cells'])
    assert 'Materialliste_Sondermaschinenbau.xlsx · Materialpreise' in labels
    assert 'Interne_Kalkulationssaetze.xlsx · Stundensaetze' in labels
    assert 'Interne_Kalkulationssaetze.xlsx · Zuschlaege' in labels
    assert not any('!' in label or 'Zeile' in label or 'BG-SPANN-001' in label for label in labels)
    assert len(labels) == len(set(labels))
