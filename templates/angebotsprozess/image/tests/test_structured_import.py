from datetime import datetime
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest

from app.config import Settings
from app.main import create_app
from app.catalog.imports import ImportProblem, Dataset, library_state, load_datasets, parse_workbook, validate_pair


ROOT = Path(__file__).parents[2] / 'testdata/Beispiel 1/Intern'
MATERIAL = next(ROOT.glob('Materialliste*.xlsx'))
CALCULATION = next(ROOT.glob('Interne_Kalkulationssaetze*.xlsx'))


def changed(path, edit):
    workbook = load_workbook(path)
    edit(workbook)
    buffer = BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


def test_actual_workbooks_and_lossless_roundtrip():
    material = parse_workbook(MATERIAL.read_bytes(), MATERIAL.name)
    calculation = parse_workbook(CALCULATION.read_bytes(), CALCULATION.name)
    assert validate_pair({'MATERIAL': material, 'KALKULATION': calculation})
    assert material.counts()['Materialpreise'] == 5
    assert calculation.counts()['Stundensaetze'] == 3
    assert calculation.counts()['Aufwandsstandards'] == 3
    assert calculation.counts()['Zuschlaege'] == 2
    assert material.tables['Materialpreise'][0]['preis_netto'] == '150'
    assert material.tables['Materialpreise'][0]['gueltig_bis'] == '2026-12-31'
    assert material.tables['Materialpreise'][0]['staffel_bis_menge'] is None
    assert material.tables['Artikel'][0]['aktiv'] is True
    assert Dataset.loads(material.dumps()) == material
    assert material.tables['Materialpreise'][0]['_sources']['preis_netto'].endswith('Materialpreise!D2')


@pytest.mark.parametrize('sheet,cell,value,message', [
    ('Metadaten', 'B2', '2.0.0', 'Strukturversion'),
    ('Metadaten', 'C2', 'OTHER', 'Erlaubte Werte'),
    ('Artikel', 'A3', 'GP-001', 'Doppelter Schlüssel'),
    ('Artikel', 'F2', 'TRUE', 'Wahrheitswert'),
    ('Artikel', 'A2', 123, 'Text erwartet'),
    ('Materialpreise', 'D2', '=100+50', 'Formeln'),
    ('Materialpreise', 'D2', '150,00', 'Excel-Zahl'),
    ('Materialpreise', 'D2', -1, 'nichtnegative'),
    ('Materialpreise', 'F2', 0, 'größer als 0'),
    ('Materialpreise', 'B2', 'UNKNOWN', 'Unbekannter Verweis'),
    ('Materialpreise', 'C2', 'UNKNOWN', 'Unbekannter Verweis'),
    ('Materialpreise', 'G2', 'KG', 'Preiseinheit'),
    ('Materialpreise', 'K2', datetime(2025, 1, 1), 'vor dem Beginn'),
    ('Materialpreise', 'J2', '2026-10-14', 'Excel-Datum'),
    ('Materialpreise', 'E2', 'ZZZ', 'Erlaubte Werte'),
    ('Materialpreise', 'I2', 0, 'größer als 0'),
    ('Baugruppenpositionen', 'C3', 10, 'Positionsnummer'),
    ('Baugruppenpositionen', 'E2', 'UNKNOWN', 'Komponente existiert nicht'),
    ('Baugruppenpositionen', 'F2', 1.5, 'ganzzahlig'),
    ('Baugruppen', 'D2', 'ARTIKELPREIS', 'Preisartikel'),
    ('Artikel', 'G1', 'extra_column', 'unbekannt'),
])
def test_invalid_material_is_rejected_with_cell_location(sheet, cell, value, message):
    content = changed(MATERIAL, lambda w: setattr(w[sheet][cell], 'value', value))
    with pytest.raises(ImportProblem, match=message):
        parse_workbook(content, 'Fehler.xlsx')


@pytest.mark.parametrize('sheet,cell,value,message', [
    ('Stundensaetze', 'B2', 'UNKNOWN', 'Unbekannter Verweis'),
    ('Aufwandsstandards', 'C2', 'UNKNOWN', 'Unbekannter Verweis'),
    ('Zuschlaege', 'D2', 'VERKAUF', 'überlappende'),
    ('Zuschlaege', 'H3', 'MECHANIK', 'Artikelgruppenfilter'),
    ('Zuschlaege', 'I2', 'KON', 'Leistungsfilter'),
    ('Zuschlaege', 'E2', 'KOSTEN_VOR_VERKAUF', 'Phase VERKAUF'),
])
def test_calculation_rules_are_validated(sheet, cell, value, message):
    content = changed(CALCULATION, lambda w: setattr(w[sheet][cell], 'value', value))
    if message == 'OK':
        assert parse_workbook(content, 'Calc.xlsx')
    else:
        with pytest.raises(ImportProblem, match=message):
            parse_workbook(content, 'Calc.xlsx')


def test_missing_optional_tables_and_reordered_columns_are_supported():
    def edit(workbook):
        for name in ['Merkmaldefinitionen', 'Artikelmerkmale', 'Lagerbestaende']:
            del workbook[name]
        sheet = workbook['Artikel']
        for row in sheet:
            row[0].value, row[1].value = row[1].value, row[0].value
    parsed = parse_workbook(changed(MATERIAL, edit), 'Material.xlsx')
    assert parsed.tables['Artikel'][0]['artikel_id'] == 'GP-001'
    assert parsed.tables['Artikelmerkmale'] == []


def test_cycle_and_overlapping_price_intervals_are_rejected():
    def cycle(w):
        w['Baugruppenpositionen']['D2'] = 'BAUGRUPPE'
        w['Baugruppenpositionen']['E2'] = 'BG-SPANN-001'
    with pytest.raises(ImportProblem, match='Zyklisch'):
        parse_workbook(changed(MATERIAL, cycle), 'Cycle.xlsx')
    def overlap(w):
        row = [cell.value for cell in w['Materialpreise'][2]]
        row[0] = 'P-NEW'
        w['Materialpreise'].append(row)
    with pytest.raises(ImportProblem, match='überlappende'):
        parse_workbook(changed(MATERIAL, overlap), 'Overlap.xlsx')


def test_price_tiers_adjacent_dates_and_distinct_suppliers_are_supported():
    def edit(w):
        sheet = w['Materialpreise']
        sheet['I2'] = 10
        row = [cell.value for cell in sheet[2]]
        row[0], row[7], row[8] = 'P-TIER', 10, None
        sheet.append(row)
        row = list(row)
        row[0], row[9], row[10] = 'P-LATER', datetime(2027, 1, 1), None
        sheet.append(row)
        w['Lieferanten'].append(['L-002', 'Other supplier', True])
        row = [cell.value for cell in sheet[2]]
        row[0], row[2] = 'P-OTHER', 'L-002'
        sheet.append(row)
    assert parse_workbook(changed(MATERIAL, edit), 'Valid.xlsx')


def test_zero_false_and_optional_empty_remain_distinct():
    def edit(w):
        w['Artikel']['F2'] = False
        w['Materialpreise']['D2'] = 0
        w['Merkmaldefinitionen'].append(['FLAG', 'Flag', 'BOOLEAN', None])
        w['Artikelmerkmale'].append(['GP-001', 'FLAG', None, None, False])
    parsed = parse_workbook(changed(MATERIAL, edit), 'Zero.xlsx')
    assert parsed.tables['Materialpreise'][0]['preis_netto'] == '0'
    assert parsed.tables['Artikel'][0]['aktiv'] is False
    flag = next(row for row in parsed.tables['Artikelmerkmale'] if row['merkmal_code'] == 'FLAG')
    assert flag['wert_bool'] is False


@pytest.mark.parametrize('name', ['Materialstruktur_Leer_v1.xlsx', 'Kalkulationsstruktur_Leer_v1.xlsx'])
def test_empty_templates_are_not_successful_imports(name):
    with pytest.raises(ImportProblem, match='Keine Geschäftsdaten'):
        parse_workbook((ROOT / name).read_bytes(), name)


@pytest.fixture
def client(tmp_path):
    settings = Settings(tmp_path, tmp_path / 'test.db', 2*1024*1024, 'alice', 'http://unused', '', 'unused')
    with TestClient(create_app(settings)) as instance:
        yield instance


def post(client, paths, *, replace=False, owner='alice'):
    return client.post('/internal-documents/structured/import', data={'replace': str(replace).lower()},
                       headers={'X-User': owner}, files=[('files', (p.name, p.read_bytes())) for p in paths], follow_redirects=False)


def test_batch_import_owner_isolation_and_sources_in_view(client):
    assert post(client, [CALCULATION, MATERIAL]).status_code == 303
    with client.app.state.database.connect() as c:
        state = library_state(c, 'alice')
        assert state['ready'] and not state['missing']
        assert c.execute('SELECT COUNT(*) FROM structured_imports').fetchone()[0] == 2
        doc_id = next(doc for doc, data in state['documents'].items() if data['dataset'].data_type == 'MATERIAL')
    view = client.get(f'/internal-documents/{doc_id}/data?sheet=Materialpreise')
    assert view.status_code == 200
    assert 'Materialpreise!D2' in view.text and '150' in view.text
    assert client.get(f'/internal-documents/{doc_id}/data', headers={'X-User': 'bob'}).status_code == 404
    assert client.get('/internal-documents', headers={'X-User': 'bob'}).text.find('Daten prüfen') == -1
    assert post(client, [MATERIAL, CALCULATION], owner='bob').status_code == 303


def test_sequential_imports_duplicate_rejection_replace_and_delete(client):
    assert post(client, [CALCULATION]).status_code == 303
    with client.app.state.database.connect() as c:
        assert library_state(c, 'alice')['missing'] == ['MATERIAL']
    assert post(client, [MATERIAL]).status_code == 303
    assert post(client, [MATERIAL]).status_code == 422
    assert post(client, [MATERIAL], replace=True).status_code == 303
    with client.app.state.database.connect() as c:
        assert library_state(c, 'alice')['ready']
        material_id = c.execute("SELECT document_id FROM structured_imports WHERE data_type='MATERIAL'").fetchone()[0]
    assert client.post(f'/internal-documents/{material_id}/delete', follow_redirects=False).status_code == 303
    with client.app.state.database.connect() as c:
        assert not library_state(c, 'alice')['ready']
    assert len(list((client.app.state.settings.data_dir / 'internal').iterdir())) == 1


def test_invalid_cross_file_reference_rolls_back_batch_and_replacement(client):
    assert post(client, [CALCULATION, MATERIAL]).status_code == 303
    payload = changed(CALCULATION, lambda w: setattr(w['Aufwandsstandards']['B2'], 'value', 'BG-UNKNOWN'))
    def send():
        return client.post('/internal-documents/structured/import', data={'replace': 'true'},
                           files=[('files', ('calc.xlsx', payload)), ('files', (MATERIAL.name, MATERIAL.read_bytes()))])
    response = send()
    assert response.status_code == 422
    assert 'Aufwandsstandards!B2' in response.text
    with client.app.state.database.connect() as c:
        assert load_datasets(c, 'alice')['KALKULATION'].tables['Aufwandsstandards'][0]['baugruppe_id'] == 'BG-SPANN-001'
        assert c.execute('SELECT COUNT(*) FROM internal_documents').fetchone()[0] == 2
    assert len(list((client.app.state.settings.data_dir / 'internal').iterdir())) == 2


def test_single_file_upload_field_autodetects_current_structure(client):
    response = client.post('/internal-documents', data={'document_type': 'Automatisch'},
                           files={'file': ('Renamed.xlsx', MATERIAL.read_bytes())}, follow_redirects=False)
    assert response.status_code == 303
    assert 'Materialkatalog · 5 Artikel · 1 Baugruppe' in client.get('/internal-documents').text
    with client.app.state.database.connect() as connection:
        assert load_datasets(connection, 'alice')['MATERIAL'].counts()['Materialpreise'] == 5


def test_batch_failure_leaves_no_partial_import(client):
    response = client.post('/internal-documents/structured/import', files=[('files', ('ok.xlsx', MATERIAL.read_bytes())), ('files', ('broken.xlsx', b'not excel'))])
    assert response.status_code == 422
    with client.app.state.database.connect() as c:
        assert c.execute('SELECT COUNT(*) FROM internal_documents').fetchone()[0] == 0
    assert not list((client.app.state.settings.data_dir / 'internal').iterdir())
