from io import BytesIO
from pathlib import Path
import time

from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest

from app.calculation.selection import calculation_context, ensure_planning
from app.config import Settings
from app.main import create_app


ROOT = Path(__file__).parents[2] / 'testdata/Beispiel 1'


@pytest.fixture
def client(tmp_path):
    settings = Settings(tmp_path, tmp_path / 'test.db', 2 * 1024 * 1024, 'alice', 'http://unused', '', 'unused', litellm_enabled=False)
    with TestClient(create_app(settings)) as instance:
        yield instance


def upload_foundations(client):
    files = [p for p in (ROOT / 'Intern').glob('*.xlsx') if 'Leer' not in p.name]
    response = client.post('/internal-documents/structured/import', files=[('files', (p.name, p.read_bytes())) for p in files], follow_redirects=False)
    assert response.status_code == 303


def run_example(client):
    upload_foundations(client)
    response = client.post('/processes', data={'customer': 'Demo Gehäusetechnik GmbH', 'project_name': 'Spannvorrichtung', 'offer_number': 'TEST-001', 'requested_delivery': '2026-12-15'}, follow_redirects=False)
    url = response.headers['location']
    pid = int(url.rsplit('/', 1)[-1])
    with client.app.state.database.connect() as c:
        c.execute("UPDATE offer_processes SET created_at='2026-10-14T12:00:00+00:00' WHERE id=?", (pid,))
    files = [(p.name, p.read_bytes()) for p in (ROOT / 'Extern').iterdir() if p.is_file()]
    assert client.post(url + '/upload-documents', files=[('files', file) for file in files], follow_redirects=False).status_code == 303
    assert client.post(url + '/process-documents', follow_redirects=False).status_code == 303
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        status = client.get(url + '/status').json()
        if status['job'] and status['job']['status'] in {'completed', 'failed'}:
            assert status['job']['status'] == 'completed', status
            return url, pid
        time.sleep(.05)
    pytest.fail('Automatic processing did not complete')


def context(client, pid):
    with client.app.state.database.connect() as c:
        return calculation_context(c, pid, 'alice', 'EUR')


def selection_payload(quantity='1', **changes):
    return {'assembly_id': 'BG-SPANN-001', 'quantity_BG-SPANN-001': quantity,
            'profil_id': 'STANDARD', 'calculation_date': '2026-10-14', **changes}


def artifact(client, pid, kind):
    with client.app.state.database.connect() as c:
        return dict(c.execute('SELECT * FROM generated_artifacts WHERE process_id=? AND artifact_type=?', (pid, kind)).fetchone())


def paragraphs(response):
    d = Document(BytesIO(response.content))
    return '\n'.join(p.text for p in d.paragraphs) + '\n' + '\n'.join(cell.text for table in d.tables for row in table.rows for cell in row.cells)


def test_actual_example_import_analyze_match_calculate_and_export(client):
    url, pid = run_example(client)
    data = context(client, pid)
    assert data['structured_active']
    assert data['calculation']['complete']
    assert not data['calculation']['approved']
    assert str(data['calculation']['sales_price']) == '1749.60'
    assert len(data['calculation_bom']) == 5
    assert len(data['cost_lines']) == 3
    assert [str(line['quantity']) for line in data['cost_lines']] == ['4', '6', '2']
    assert str(data['calculation']['material_cost']) == '580.00'
    assert str(data['calculation']['labor_cost']) == '820.00'
    assert not data['calculation']['warnings']
    assert not data['calculation']['review_missing']
    page = client.get(url)
    assert page.status_code == 200
    assert '1.749,60' in page.text and 'Pneumatische Tisch-Spannvorrichtung' in page.text
    assert 'Einzelpreis fehlt' not in page.text
    offer = artifact(client, pid, 'Angebot')
    text = paragraphs(client.get(f"{url}/artifacts/{offer['id']}"))
    assert '1.749,60 EUR' in text
    assert 'fachliche Freigabe ausstehend' in text
    assert 'Konstruktion' in text and 'Funktionsprüfung' in text
    assert 'Stundensatz' not in text
    workbook_artifact = artifact(client, pid, 'Materialvorschlag')
    workbook = load_workbook(BytesIO(client.get(f"{url}/artifacts/{workbook_artifact['id']}").content), data_only=True)
    assert 'Kalkulation' in workbook.sheetnames
    assert len(workbook['Materialvorschlag']['A']) == 6
    assert any(cell.value == 'Grundplatte 400 x 300' for row in workbook['Materialvorschlag'] for cell in row)
    assert len(workbook['Arbeitspakete']['A']) == 4
    workbook.close()


def test_review_is_bound_to_sources_and_quantity_changes(client):
    url, pid = run_example(client)
    response = client.post(url + '/structured-calculation', data=selection_payload(reviewed='on'), follow_redirects=False)
    assert response.status_code == 303
    assert context(client, pid)['calculation']['approved']
    offer = artifact(client, pid, 'Angebot')
    assert 'fachliche Freigabe ausstehend' not in paragraphs(client.get(f"{url}/artifacts/{offer['id']}"))
    assert client.post(url + '/structured-calculation', data=selection_payload('2'), follow_redirects=False).status_code == 303
    assert str(context(client, pid)['calculation']['sales_price']) == '3139.20'
    assert not context(client, pid)['calculation']['approved']
    assert client.post(url + '/structured-calculation', data=selection_payload(reviewed='on'), follow_redirects=False).status_code == 303
    assert context(client, pid)['calculation']['approved']
    with client.app.state.database.connect() as c:
        c.execute("UPDATE documents SET sha256='changed-source' WHERE process_id=?", (pid,))
    assert not context(client, pid)['calculation']['approved']
    assert 'fachliche Freigabe ausstehend' in paragraphs(client.get(f"{url}/artifacts/{offer['id']}"))


def test_invalid_selection_and_ownership_do_not_overwrite_existing_config(client):
    url, pid = run_example(client)
    original = context(client, pid)['structured_config']
    for changes in [{'quantity_BG-SPANN-001': 'nan'}, {'quantity_BG-SPANN-001': '1.5'}, {'calculation_date': ''}, {'profil_id': 'UNKNOWN'}, {'assembly_id': 'UNKNOWN'}]:
        response = client.post(url + '/structured-calculation', data=selection_payload(**changes), follow_redirects=False)
        assert response.status_code == 303
        assert 'calculation_error=' in response.headers['location']
        assert context(client, pid)['structured_config'] == original
    assert client.post(url + '/structured-calculation', data=selection_payload(), headers={'X-User': 'bob'}).status_code == 404


def test_expired_price_remains_open_and_page_and_exports_render(client):
    url, pid = run_example(client)
    response = client.post(url + '/structured-calculation', data=selection_payload(calculation_date='2027-01-01'), follow_redirects=False)
    assert response.status_code == 303
    assert not context(client, pid)['calculation']['complete']
    assert context(client, pid)['calculation']['sales_price'] is None
    assert client.get(url).status_code == 200
    offer = artifact(client, pid, 'Angebot')
    assert '1.749,60 EUR' not in paragraphs(client.get(f"{url}/artifacts/{offer['id']}"))


def test_manual_switch_is_unavailable_and_data_deletion_blocks_price(client):
    url, pid = run_example(client)
    assert client.post(url + '/structured-calculation/manual', follow_redirects=False).status_code == 404
    assert context(client, pid)['structured_active']
    assert str(context(client, pid)['calculation']['sales_price']) == '1749.60'
    with client.app.state.database.connect() as c:
        doc_id = c.execute("SELECT document_id FROM structured_imports WHERE owner='alice' AND data_type='MATERIAL'").fetchone()[0]
    assert client.post(f'/internal-documents/{doc_id}/delete', follow_redirects=False).status_code == 303
    assert context(client, pid)['structured_active']
    assert not context(client, pid)['calculation']['complete']
    assert client.get(url).status_code == 200


def test_open_points_require_assumption_for_approval_but_allow_draft_price(client):
    url, pid = run_example(client)
    with client.app.state.database.connect() as c:
        req = c.execute('SELECT id FROM requirements WHERE process_id=? LIMIT 1', (pid,)).fetchone()[0]
        c.execute("UPDATE requirements SET kind='Klärungspunkt' WHERE id=?", (req,))
    assert context(client, pid)['calculation']['complete']
    result = client.post(url + '/structured-calculation', data=selection_payload(reviewed='on'), follow_redirects=False)
    assert 'calculation_error=' in result.headers['location']
    assert not context(client, pid)['calculation']['approved']
    assert client.post(url + '/structured-calculation', data=selection_payload(reviewed='on', scope_notes='Geprüfte Ausführung gemäß Kundenbestätigung; offener Punkt im Angebot ausdrücklich als Annahme festgehalten.'), follow_redirects=False).status_code == 303
    assert context(client, pid)['calculation']['approved']


def test_missing_selection_stays_open_on_reads_and_only_planning_creates_a_quote(client):
    url, pid = run_example(client)
    with client.app.state.database.connect() as c:
        c.execute('DELETE FROM structured_quotes WHERE process_id=?', (pid,))
    data = context(client, pid)
    assert not data['structured_active']
    assert data['calculation']['mode'] == 'structured'
    assert not data['calculation']['complete'] and data['calculation']['sales_price'] is None
    assert data['calculation']['missing']
    assert data['calculation_bom'] == data['cost_lines'] == data['solution_plans'] == []
    assert client.get(url).status_code == 200
    with client.app.state.database.connect() as c:
        assert c.execute('SELECT COUNT(*) FROM structured_quotes WHERE process_id=?', (pid,)).fetchone()[0] == 0
        assert ensure_planning(c, pid, 'alice', 'EUR')
    assert str(context(client, pid)['calculation']['sales_price']) == '1749.60'


def test_automatic_quantities_preserve_customer_sources_in_internal_export(client):
    url, pid = run_example(client)
    sources = context(client, pid)['calculation']['source_cells']
    assert any('Kundenanfrage' in source or 'Technische_Spezifikation' in source for source in sources)


def test_running_analysis_revokes_approval_while_previous_text_is_still_present(client):
    url, pid = run_example(client)
    assert client.post(url + '/structured-calculation', data=selection_payload(reviewed='on'), follow_redirects=False).status_code == 303
    assert context(client, pid)['calculation']['approved']
    with client.app.state.database.connect() as c:
        c.execute("UPDATE offer_processes SET status='Analyse läuft' WHERE id=?", (pid,))
    data = context(client, pid)
    assert data['calculation']['complete']
    assert not data['calculation']['approved']
    assert data['calculation']['review_missing']
