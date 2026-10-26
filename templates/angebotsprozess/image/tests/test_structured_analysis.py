from pathlib import Path

from app.intelligence.analysis import heuristic_requirements
from app.documents.extraction import extract_text


ROOT = Path(__file__).parents[2] / 'testdata/Beispiel 1/Extern'


def test_actual_customer_workbook_retains_scope_qty_units_and_customer_provisions():
    path = next(ROOT.glob('*.xlsx'))
    text = extract_text(path)
    result = heuristic_requirements([{'id': 1, 'name': path.name, 'text': text}])
    supplier = [row for row in result if row['text'].startswith('LF-')]
    customer = [row for row in result if row['text'].startswith('BE-')]
    assert len(supplier) == 5
    assert len(customer) == 3
    assert all(row['category'] == 'Material' for row in supplier)
    assert all(row['category'] == 'Kundenseitige Leistungen' for row in customer)
    assert any('Spannmodule | 2 | Stück' in row['text'] for row in supplier)
    assert any('Anfragemenge (Stück) | 1' in row['text'] for row in result)
    for row in supplier + customer:
        number = int(row['source_locator'].rsplit(' ', 1)[1])
        assert row['text'] == text.splitlines()[number - 1]
    assert not any(row['text'].startswith(('Position |', 'Angabe |', 'Dokument-ID |', 'Anfragenummer |', 'Ausgabedatum |', 'Revision |', 'Kunde |', 'Bezug |', 'Testdokument |')) for row in result)


def test_actual_customer_request_retains_explicit_request_services_and_terms():
    path = next(ROOT.glob('*.docx'))
    result = heuristic_requirements([{'id': 2, 'name': path.name, 'text': extract_text(path)}])
    texts = [row['text'] for row in result]
    assert any('Angebot für 1 Stück' in text for text in texts)
    assert any('Konstruktion, vollständige Montage und Funktionsprüfung' in text for text in texts)
    assert any('30 Kalendertagen' in text and '14 Kalendertagen' in text for text in texts)
    assert any('Versand, Reise und Montage' in text for text in texts)
    assert any('Keine Alternativvarianten oder optionalen Lieferpositionen.' in text for text in texts)
    provisions = [row for row in result if 'Wir stellen 1 Arbeitstisch' in row['text']]
    assert len(provisions) == 1
    assert provisions[0]['category'] == 'Kundenseitige Leistungen'
    assert not any(text.startswith(('Demo Gehäusetechnik', 'Anfrage K-', 'Sehr geehrte', 'Anlage:', 'Testdokument:', 'Mit freundlichen')) for text in texts)


def test_structured_positions_use_table_schema_not_example_specific_code_prefix():
    text = ('[Tabelle: Artikelbedarf]\n'
            'Einheit | Technische Vorgabe | Menge | Bestandteil | Kategorie | Position\n'
            'Stück | M12, Edelstahl | 12 | Schraube | Lieferumfang | X-123\n'
            'Stück | Vom Kunden bereitgestellt | 1 | Hebezeug | Bauseitig | CUSTOMER-42\n')
    result = heuristic_requirements([{'id': 3, 'name': 'Andere.xlsx', 'text': text}])
    assert len(result) == 2
    assert result[0]['text'] == text.splitlines()[2]
    assert result[0]['category'] == 'Material'
    assert result[1]['category'] == 'Kundenseitige Leistungen'


def test_property_metadata_is_ignored_even_if_it_contains_normative_words():
    text = ('[Tabelle: Vorgaben]\nAngabe | Kundenanforderung\n'
            'Dokument-ID | DOC-01 muss auf Deckblatt erscheinen\n'
            'Bezug | Muss mit anderem Dokument gelesen werden\n'
            'Testdokument | Muss als Test behandelt werden\n'
            'Versorgungsdruck (bar) | 8\n'
            'Funktionsprüfung | Prüfung der Dichtheit beim Lieferanten\n')
    result = heuristic_requirements([{'id': 7, 'name': 'Vorgaben.xlsx', 'text': text}])
    assert [row['text'] for row in result] == ['Versorgungsdruck (bar) | 8', 'Funktionsprüfung | Prüfung der Dichtheit beim Lieferanten']


def test_duplicate_identical_rows_do_not_create_duplicate_requirements():
    line = 'A-1 | Lieferumfang | Ventil | 1 | Stück | 8 bar'
    text = 'Position | Kategorie | Bestandteil | Menge | Einheit | Technische Vorgabe\n' + line + '\n' + line
    result = heuristic_requirements([{'id': 7, 'name': 'Vorgaben.xlsx', 'text': text}])
    assert len(result) == 1
    assert result[0]['source_locator'] == 'Vorgaben.xlsx, Zeile 2'


def test_other_legacy_heuristic_and_plain_noise_are_unchanged():
    text = 'Projektübersicht\nSehr geehrte Damen und Herren,\nDie Anlage muss 200 Teile pro Stunde verarbeiten.\nLiefertermin ist der 10. Mai.\n20 | HMI-15 | Bedienpanel | 1 | Stk. | deutsch\nMit freundlichen Grüßen'
    result = heuristic_requirements([{'id': 7, 'name': 'Vorgaben.txt', 'text': text}])
    assert len(result) == 3
    assert result[0]['confidence'] == .55
    assert all(row['kind'] == 'Anforderung' for row in result)
