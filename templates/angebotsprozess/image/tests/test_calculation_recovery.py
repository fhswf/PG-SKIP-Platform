"""Recover a currency mismatch using complete versioned catalog calculations."""
from copy import deepcopy
import json
import time

import pytest

from app.calculation.selection import calculation_context, selection_options
from app.db import now
from test_structured_workflow import ROOT, artifact, client, paragraphs, upload_foundations


@pytest.fixture
def usd_example(client):
    upload_foundations(client)
    created = client.post('/processes', data={
        'customer': 'Demo Gehäusetechnik GmbH', 'project_name': 'Spannvorrichtung',
        'offer_number': 'CURRENCY-RECOVERY', 'currency': 'USD',
    }, follow_redirects=False)
    url = created.headers['location']
    pid = int(url.rsplit('/', 1)[-1])
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE offer_processes SET created_at='2026-10-14T12:00:00+00:00' WHERE id=?", (pid,))
    files = [path for path in (ROOT / 'Extern').iterdir() if path.is_file()]
    uploaded = client.post(url + '/upload-documents',
                           files=[('files', (path.name, path.read_bytes())) for path in files], follow_redirects=False)
    assert uploaded.status_code == 303
    assert client.post(url + '/process-documents', follow_redirects=False).status_code == 303
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        state = client.get(url + '/status').json()
        if state['job'] and state['job']['status'] in {'completed', 'failed'}:
            assert state['job']['status'] == 'completed', state
            break
        time.sleep(.05)
    else:
        pytest.fail('Document processing did not complete')
    return client, url, pid


def state(example):
    client, _, pid = example
    with client.app.state.database.connect() as connection:
        currency = connection.execute('SELECT currency FROM offer_processes WHERE id=?', (pid,)).fetchone()[0]
        context = calculation_context(connection, pid, 'alice', currency)
        return currency, context


def snapshot(example):
    client, _, pid = example
    with client.app.state.database.connect() as connection:
        return {table: [dict(row) for row in connection.execute(f'SELECT * FROM {table} WHERE {key}=?', (pid,))]
                for table, key in (('offer_processes', 'id'), ('structured_quotes', 'process_id'),
                                   ('audit_events', 'process_id'),
                                   ('generated_artifacts', 'process_id'), ('jobs', 'process_id'))}


def change_profiles(example, edit):
    client, _, _ = example
    with client.app.state.database.connect() as connection:
        row = connection.execute("SELECT document_id,payload FROM structured_imports WHERE owner='alice' AND data_type='KALKULATION'").fetchone()
        payload = json.loads(row['payload'])
        edit(payload['tables'])
        connection.execute('UPDATE structured_imports SET payload=? WHERE document_id=?',
                           (json.dumps(payload), row['document_id']))


def test_explicit_currency_correction_uses_real_example_prices_and_queues_summary(usd_example):
    client, url, pid = usd_example
    currency, context = state(usd_example)
    assert currency == 'USD'
    assert not context['structured_active']
    assert not context['calculation']['complete']
    assert context['calculation']['sales_price'] is None
    assert context['structured_options']['profile_currencies'] == ['EUR']
    response = client.post(url + '/calculation/currency', data={'currency': 'EUR'}, follow_redirects=False)
    assert response.status_code == 303
    assert 'calculation_error=' not in response.headers['location']
    currency, context = state(usd_example)
    assert currency == 'EUR'
    assert context['structured_active'] and context['calculation']['complete']
    assert str(context['calculation']['sales_price']) == '1749.60'
    after = snapshot(usd_example)
    explanation_jobs = [job for job in after['jobs'] if job['job_type'] == 'price_explanation']
    assert len(explanation_jobs) == 1
    assert any(event['action'] == 'Angebotswährung geändert' and 'USD → EUR' in event['details']
               for event in after['audit_events'])
    offer = artifact(client, pid, 'Angebot')
    text = paragraphs(client.get(f"{url}/artifacts/{offer['id']}"))
    assert '1.749,60 EUR' in text and 'USD' not in text


@pytest.mark.parametrize('currency', ['USD', 'CHF', 'ZZZ', ''])
def test_currency_without_unique_active_profile_is_rejected_atomically(usd_example, currency):
    client, url, _ = usd_example
    before = snapshot(usd_example)
    response = client.post(url + '/calculation/currency', data={'currency': currency}, follow_redirects=False)
    assert response.status_code in {303, 422}
    if response.status_code == 303:
        assert 'calculation_error=' in response.headers['location']
    assert snapshot(usd_example) == before


def test_other_owner_cannot_change_currency(usd_example):
    client, url, _ = usd_example
    before = snapshot(usd_example)
    response = client.post(url + '/calculation/currency', data={'currency': 'EUR'}, headers={'X-User': 'bob'})
    assert response.status_code == 404
    assert snapshot(usd_example) == before


@pytest.mark.parametrize('busy', ['status', 'queued-job'])
def test_processing_must_finish_before_changing_currency(usd_example, busy):
    client, url, pid = usd_example
    with client.app.state.database.connect() as connection:
        if busy == 'status':
            connection.execute("UPDATE offer_processes SET status='Automatische Verarbeitung läuft' WHERE id=?", (pid,))
        else:
            # A running job also blocks a change if its display status is stale.
            connection.execute("INSERT INTO jobs(process_id,job_type,status,created_at,updated_at) VALUES(?,'full_process','running',?,?)",
                               (pid, now(), now()))
    before = snapshot(usd_example)
    response = client.post(url + '/calculation/currency', data={'currency': 'EUR'}, follow_redirects=False)
    assert response.status_code == 303 and 'calculation_error=' in response.headers['location']
    assert snapshot(usd_example) == before
    # The fixture's real worker must not pick up this artificial job.
    with client.app.state.database.connect() as connection:
        connection.execute("DELETE FROM jobs WHERE process_id=? AND status='running'", (pid,))


def test_missing_or_ambiguous_profile_keeps_currency_and_previous_selection(usd_example):
    client, url, _ = usd_example
    for edit in (
        lambda tables: tables['Profile'][0].update(aktiv=False),
        lambda tables: tables['Profile'].extend([{**deepcopy(tables['Profile'][0]), 'profil_id': 'SECOND', 'aktiv': True}]),
    ):
        # Reactivate STANDARD before adding another active EUR profile.
        change_profiles(usd_example, lambda tables: tables['Profile'][0].update(aktiv=True))
        change_profiles(usd_example, edit)
        before = snapshot(usd_example)
        response = client.post(url + '/calculation/currency', data={'currency': 'EUR'}, follow_redirects=False)
        assert response.status_code == 303 and 'calculation_error=' in response.headers['location']
        assert snapshot(usd_example) == before


@pytest.mark.parametrize('problem', ['unknown-assembly', 'expired-date', 'missing-foundations'])
def test_incomplete_calculation_keeps_previous_currency_and_saved_selection(usd_example, problem):
    client, url, pid = usd_example
    if problem == 'missing-foundations':
        with client.app.state.database.connect() as connection:
            connection.execute("DELETE FROM structured_imports WHERE owner='alice' AND data_type='KALKULATION'")
    else:
        config = {'selections': [{'baugruppe_id': 'BG-SPANN-001', 'menge': '1'}],
                  'profil_id': 'STANDARD', 'calculation_date': '2026-10-14',
                  'supplier_choices': {}, 'scope_notes': ''}
        if problem == 'unknown-assembly':
            config['selections'][0]['baugruppe_id'] = 'REMOVED'
        else:
            config['calculation_date'] = '2027-01-01'
        with client.app.state.database.connect() as connection:
            connection.execute('INSERT INTO structured_quotes(process_id,config,review_fingerprint) VALUES(?,?,?)',
                               (pid, json.dumps(config), 'keep-review'))
    before = snapshot(usd_example)
    response = client.post(url + '/calculation/currency', data={'currency': 'EUR'}, follow_redirects=False)
    assert response.status_code == 303 and 'calculation_error=' in response.headers['location']
    assert snapshot(usd_example) == before


def test_existing_selection_is_preserved_and_review_revoked_when_profile_changes(usd_example):
    client, url, pid = usd_example
    assert client.post(url + '/calculation/currency', data={'currency': 'EUR'}, follow_redirects=False).status_code == 303
    with client.app.state.database.connect() as connection:
        # A new catalog profile replaces the previous profile without changing scope.
        config = json.loads(connection.execute('SELECT config FROM structured_quotes WHERE process_id=?', (pid,)).fetchone()[0])
        config['selections'][0]['menge'] = '2'
        config['scope_notes'] = 'Geprüfte Kundenannahme beibehalten.'
        connection.execute('UPDATE structured_quotes SET config=?,review_fingerprint=? WHERE process_id=?',
                           (json.dumps(config), 'old-review', pid))
    def replace_profile(tables):
        tables['Profile'][0]['profil_id'] = 'NEW-EUR'
        for name in ('Stundensaetze', 'Zuschlaege'):
            for row in tables[name]:
                row['profil_id'] = 'NEW-EUR'
    change_profiles(usd_example, replace_profile)
    response = client.post(url + '/calculation/currency', data={'currency': 'EUR'}, follow_redirects=False)
    assert response.status_code == 303 and 'calculation_error=' not in response.headers['location']
    currency, context = state(usd_example)
    assert currency == 'EUR'
    assert context['structured_config'] == {**config, 'profil_id': 'NEW-EUR'}
    assert not context['calculation']['approved']
    assert str(context['calculation']['sales_price']) == '3139.20'
    with client.app.state.database.connect() as connection:
        assert connection.execute('SELECT review_fingerprint FROM structured_quotes WHERE process_id=?', (pid,)).fetchone()[0] == ''


def test_available_profile_currencies_are_sorted_unique_and_exclude_inactive(usd_example):
    client, _, pid = usd_example
    def add_profiles(tables):
        original = tables['Profile'][0]
        tables['Profile'].extend([{**deepcopy(original), 'profil_id': key, 'zielwaehrung': currency, 'aktiv': active}
                                 for key, currency, active in [('DUPLICATE', 'EUR', True), ('US', 'USD', True), ('INACTIVE', 'CHF', False)]])
    change_profiles(usd_example, add_profiles)
    with client.app.state.database.connect() as connection:
        assert selection_options(connection, pid, 'alice')['profile_currencies'] == ['EUR', 'USD']
