import re

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_request_filters_sorting_and_owner_scope(tmp_path):
    settings = Settings(tmp_path, tmp_path / 'test.db', 1024 * 1024, 'alice', 'http://unused', '', 'chat-model')
    with TestClient(create_app(settings)) as client:
        rows = [
            ('alice', 'Zeta', 'Motor', 'Störung', 'hoch', 'Analysiert', '2026-01-01', '2026-01-03'),
            ('alice', 'Alpha', 'Ventil', 'Ersatzteil', 'normal', 'Gelöst', '2026-01-02', '2026-01-02'),
            ('alice', 'Beta', 'Antrieb', None, None, 'Erfasst', '2026-01-03', '2026-01-01'),
            ('bob', 'Zeta', 'Geheim', 'Störung', 'hoch', 'Analysiert', '2026-01-04', '2026-01-04'),
        ]
        with client.app.state.database.connect() as connection:
            connection.executemany(
                'INSERT INTO service_requests(owner,customer_name,subject,category,priority,status,created_at,updated_at,customer_email,request_text) '
                "VALUES (?,?,?,?,?,?,?,?, 'kunde@example.org', 'Öl prüfen')", rows,
            )

        def results(**params):
            response = client.get('/intern', params=params)
            assert response.status_code == 200
            return [int(value) for value in re.findall(r'href="/requests/(\d+)"', response.text)]

        assert results() == [1, 2, 3]
        assert results(sort='newest') == [3, 2, 1]
        assert results(sort='oldest') == [1, 2, 3]
        assert results(sort='customer') == [2, 3, 1]
        assert results(sort='subject') == [3, 1, 2]
        assert results(sort='priority') == [1, 2, 3]
        assert results(q='  ZETA ', status='Analysiert', category='Störung', priority='hoch') == [1]
        assert results(q='ÖL') == [1, 2, 3]
        assert results(q='EXAMPLE.ORG') == [1, 2, 3]
        assert results(q='ventil') == [2]
        assert results(category='unassigned', priority='unassigned') == [3]
        assert results(status='Gelöst', priority='hoch') == []
        assert results(sort='invalid', category='invalid') == [1, 2, 3]
        filtered = client.get('/intern', params={'q': 'Motor', 'priority': 'hoch'}).text
        assert '1 von 3' in filtered
        assert 'value="Motor"' in filtered
        assert 'value="hoch" selected' in filtered
        assert 'Keine Serviceanfragen passen' in client.get('/intern', params={'q': 'unbekannt'}).text
        other = client.get('/intern', headers={'X-User': 'bob'}).text
        assert re.findall(r'href="/requests/(\d+)"', other) == ['4']


def test_current_status_filters_include_legacy_work_and_open_customer_questions(tmp_path):
    settings = Settings(tmp_path, tmp_path / 'test.db', 1024, 'alice', 'http://unused', '', 'chat-model')
    with TestClient(create_app(settings)) as client:
        with client.app.state.database.connect() as connection:
            for status in ('Erfasst', 'Analysiert', 'Antwortentwurf', 'Freigegeben', 'Rückfrage offen', 'Aktion erstellt', 'Gelöst'):
                connection.execute(
                    'INSERT INTO service_requests(owner,customer_name,customer_email,subject,request_text,status,created_at,updated_at) '
                    'VALUES (?,?,?,?,?,?,?,?)', ('alice', 'Kunde', 'kunde@example.org', status, 'Eine Testanfrage.', status, '2026-01-01', '2026-01-01'),
                )

        def ids(status):
            return set(re.findall(r'href="/requests/(\d+)"', client.get('/intern', params={'status': status}).text))

        assert ids('Antwortentwurf') == {'2', '3', '4'}
        assert ids('Freigegeben') == ids('Antwortentwurf')
        assert ids('Rückfrage offen') == {'5'}
        assert ids('open') == {'1', '2', '3', '4', '5', '6'}
        assert ids('Aktion erstellt') == {'6'}
        assert ids('Gelöst') == {'7'}
