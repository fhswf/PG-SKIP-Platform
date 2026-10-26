import csv
import io
import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.mark.parametrize('category', ('Ersatzteil', 'Störung', 'Wartung', 'Anfrage'))
@pytest.mark.parametrize('action_type', ('Materialbestellung', 'Support-Ticket', 'Wartungsauftrag', 'Vertriebsanfrage'))
def test_all_internal_forwarding_types_are_available_for_every_request_category(tmp_path, category, action_type):
    settings = Settings(tmp_path, tmp_path / 'test.db', 1024 * 1024, 'alice', 'http://unused', '', 'chat-model')
    with TestClient(create_app(settings)) as client:
        created = client.post('/requests', data={
            'customer_name': 'Kunde', 'customer_email': 'kunde@example.org', 'subject': 'Information',
            'request_text': 'Bitte senden Sie Informationen.', 'intent': 'analyze',
        }, follow_redirects=False)
        url = created.headers['location'].split('#')[0]
        with client.app.state.database.connect() as c:
            initial_item = dict(c.execute('SELECT * FROM service_requests').fetchone())
            initial_actions = [dict(row) for row in c.execute('SELECT * FROM service_actions ORDER BY id')]
        data = {'category': category, 'priority': 'normal', 'response_text': 'Aktuelle Kundenantwort.',
                'intent': 'delegate', 'action_type': action_type, 'internal_note': 'Bitte prüfen'}
        assert client.post(url + '/review', data=data, headers={'X-User': 'bob'}).status_code == 404
        for invalid_type in ('unbekannt', 'E-Mail-Antwort'):
            assert client.post(url + '/review', data={**data, 'action_type': invalid_type}).status_code == 422
        with client.app.state.database.connect() as c:
            assert [dict(row) for row in c.execute('SELECT * FROM service_actions ORDER BY id')] == initial_actions
            assert dict(c.execute('SELECT * FROM service_requests').fetchone()) == initial_item
        page = client.post(url + '/review', data=data)
        assert page.status_code == 200
        assert set(page.context['forwarding_options']) == {'Materialbestellung', 'Support-Ticket', 'Wartungsauftrag', 'Vertriebsanfrage'}
        assert page.context['selected_forwarding_type'] == action_type
        assert client.post(url + '/actions', data={'action_type': 'unbekannt'}).status_code == 422
        with client.app.state.database.connect() as c:
            action = c.execute('SELECT * FROM service_actions WHERE action_type=? ORDER BY id DESC LIMIT 1', (action_type,)).fetchone()
        assert action['action_type'] == action_type
        assert json.loads(action['payload'])['category'] == category
        download = client.get(f'{url}/actions/{action["id"]}/download')
        assert download.status_code == 200
        if action_type in {'Materialbestellung', 'Vertriebsanfrage'}:
            assert download.headers['content-type'].startswith('text/csv')
            row = list(csv.DictReader(io.StringIO(download.content.decode('utf-8-sig')), delimiter=';'))[0]
            assert row['Vorgangsnummer'] == str(action['service_request_id'])
            if action_type == 'Vertriebsanfrage':
                assert row['Kategorie'] == category
                assert row['Kunde'] == 'Kunde' and row['Betreff'] == 'Information'
            else:
                assert row['Bestellreferenz'] == f'SKIP-SRV-{action["service_request_id"]}-EK'
            assert data['internal_note'] not in download.text
        else:
            assert f'Typ: {action_type}' in download.text
            assert data['internal_note'] in download.text
        assert data['response_text'] not in download.text
        assert json.loads(action['payload'])['body'] == data['internal_note']
        assert json.loads(action['payload'])['customer_response'] == data['response_text']
        assert json.loads(action['payload'])['internal_note'] == data['internal_note']
        assert client.get(f'{url}/actions/{action["id"]}/download', headers={'X-User': 'bob'}).status_code == 404
        if action_type in {'Materialbestellung', 'Wartungsauftrag'}:
            exported = client.get(f'{url}/actions/{action["id"]}/erp-download')
            assert exported.status_code == 200
            assert exported.headers['content-type'].startswith('text/csv')
            assert exported.content == client.get(f'{url}/actions/{action["id"]}/csv-download').content
        if action_type not in {'Materialbestellung', 'Vertriebsanfrage'}:
            assert 'Bitte prüfen' in download.text
        home = client.get('/intern').text
        card = home.split('<article class="request-card">', 1)[1].split('</article>', 1)[0]
        assert f'href="{url}"' in card
        assert f'href="{url}#actions"' in card
        assert f'<strong>{action_type}</strong>' in card
        assert 'noch nicht übermittelt' in card
        assert 'request-follow-ups' not in client.get('/intern', params={'q': 'KeinTreffer'}).text
        assert 'request-follow-ups' not in client.get('/intern', headers={'X-User': 'bob'}).text
        # Multiple follow-ups remain within their parent card; the closing email is not a follow-up.
        assert client.post(url + '/review', data=data).status_code == 200
        assert client.post(url + '/review', data={**data, 'intent': 'complete'}).status_code == 200
        home = client.get('/intern').text
        assert home.count('<article class="request-card">') == 1
        assert home.count(f'href="{url}#actions"') == len(initial_actions) + 2
        assert '<strong>E-Mail-Antwort</strong>' not in home


def test_direct_action_route_accepts_every_internal_type_and_legacy_email_action(tmp_path):
    settings = Settings(tmp_path, tmp_path / 'test.db', 1024 * 1024, 'alice', 'http://unused', '', 'chat-model')
    with TestClient(create_app(settings)) as client:
        created = client.post('/requests', data={
            'customer_name': 'Kunde', 'customer_email': 'kunde@example.org', 'subject': 'Information',
            'request_text': 'Bitte senden Sie Informationen.', 'intent': 'analyze',
        }, follow_redirects=False)
        url = created.headers['location'].split('#')[0]
        approved = client.post(url + '/review', data={
            'category': 'Anfrage', 'priority': 'normal', 'response_text': 'Aktuelle Kundenantwort.',
            'intent': 'follow_up',
        }, follow_redirects=False)
        assert approved.status_code == 303
        types = ('Materialbestellung', 'Support-Ticket', 'Wartungsauftrag', 'Vertriebsanfrage', 'E-Mail-Antwort')
        for action_type in types:
            action_data = {'action_type': action_type, 'internal_note': 'Bitte intern prüfen'}
            assert client.post(url + '/actions', data=action_data, headers={'X-User': 'bob'}).status_code == 404
            assert client.post(url + '/actions', data=action_data, follow_redirects=False).status_code == 303
        assert client.post(url + '/actions', data={'action_type': 'unbekannt'}).status_code == 422
        with client.app.state.database.connect() as connection:
            assert {row['action_type'] for row in connection.execute('SELECT * FROM service_actions')} == set(types)


@pytest.mark.parametrize('invalid_type', ('unbekannt', 'E-Mail-Antwort', 'Support-Ticket '))
def test_invalid_internal_choice_does_not_change_saved_review_or_create_action(tmp_path, invalid_type):
    settings = Settings(tmp_path, tmp_path / 'test.db', 1024 * 1024, 'alice', 'http://unused', '', 'chat-model')
    with TestClient(create_app(settings)) as client:
        created = client.post('/requests', data={
            'customer_name': 'Kunde', 'customer_email': 'kunde@example.org', 'subject': 'Information',
            'request_text': 'Bitte senden Sie Informationen.', 'intent': 'analyze',
        }, follow_redirects=False)
        url = created.headers['location'].split('#')[0]
        with client.app.state.database.connect() as connection:
            before = dict(connection.execute('SELECT * FROM service_requests').fetchone())
            initial_actions = [dict(row) for row in connection.execute('SELECT * FROM service_actions ORDER BY id')]
        response = client.post(url + '/review', data={
            'category': 'Anfrage', 'priority': 'normal', 'response_text': 'Geänderte Kundenantwort.',
            'intent': 'delegate', 'action_type': invalid_type, 'internal_note': 'Geänderte interne Notiz.',
        })
        assert response.status_code == 422
        with client.app.state.database.connect() as connection:
            assert dict(connection.execute('SELECT * FROM service_requests').fetchone()) == before
            assert [dict(row) for row in connection.execute('SELECT * FROM service_actions ORDER BY id')] == initial_actions
