from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_public_intake_and_internal_workspace_are_separate(tmp_path):
    settings = Settings(tmp_path, tmp_path / 'test.db', 1024 * 1024, 'team', 'http://unused', '', 'chat-model')
    with TestClient(create_app(settings)) as client:
        assert client.get('/', follow_redirects=False).headers['location'] == '/anfrage'
        public = client.get('/anfrage')
        assert public.status_code == 200
        assert 'name="request_text"' in public.text
        for internal in ('/intern', '/inventory', '/knowledge', 'Service Desk', 'request-list'):
            assert internal not in public.text
        data = {'customer_name': 'Kunde', 'customer_email': 'kunde@example.org', 'subject': 'Maschine defekt',
                'request_text': 'Bitte prüfen Sie unsere Maschine.'}
        for changes in ({'customer_name': '  '}, {'subject': ' '}, {'customer_email': 'ungueltig'}, {'request_text': '   '}):
            assert client.post('/anfrage', data={**data, **changes}).status_code == 422
        response = client.post('/anfrage', data={**data, 'owner': 'attacker', 'status': 'Gelöst'},
                               headers={'X-User': 'attacker'}, follow_redirects=False)
        assert response.status_code == 303
        assert response.headers['location'] == '/anfrage/gesendet'
        confirmation = client.get(response.headers['location']).text
        assert 'Vielen Dank' in confirmation
        assert '/requests/' not in confirmation
        with client.app.state.database.connect() as c:
            item = c.execute('SELECT * FROM service_requests').fetchone()
            assert item['owner'] == 'team'
            assert item['status'] == 'Erfasst'
            assert item['response_text'] is None
            assert c.execute('SELECT COUNT(*) FROM service_requests').fetchone()[0] == 1
        home = client.get('/intern')
        assert home.status_code == 200  # Authentication deliberately deferred.
        assert data['subject'] in home.text
        assert 'name="request_text"' not in home.text
        assert 'href="/anfrage"' in home.text
        assert 'Maschine defekt' not in client.get('/anfrage').text
