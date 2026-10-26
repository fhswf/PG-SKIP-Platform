"""Keep identity headers and owner isolation intact through the shared dependency."""
from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.main import create_app


@pytest.fixture
def client(tmp_path):
    settings = Settings(tmp_path, tmp_path / 'test.db', 1024, 'DEFAULT@example.org',
                        'http://unused', '', 'unused', litellm_enabled=False)
    with TestClient(create_app(settings)) as instance:
        yield instance


@pytest.mark.parametrize('headers,expected', [
    ({}, 'default@example.org'),
    ({'X-User': ' Alice@Example.org '}, 'alice@example.org'),
    ({'X-User': 'alice@example.org', 'X-Forwarded-User': ' BOB@Example.org '}, 'bob@example.org'),
    ({'X-User': 'alice@example.org', 'X-Forwarded-User': ''}, 'alice@example.org'),
])
def test_identity_headers_preserve_precedence_and_owned_access(client, headers, expected):
    response = client.post('/processes', data={
        'customer': 'Testkunde', 'project_name': 'Identitätsprüfung', 'offer_number': 'AUTH-1',
    }, headers=headers, follow_redirects=False)
    assert response.status_code == 303
    url = response.headers['location']
    assert client.get(url, headers={'X-User': expected}).status_code == 200
    assert client.get(url, headers={'X-User': 'other@example.org'}).status_code == 404
    with client.app.state.database.connect() as connection:
        assert connection.execute('SELECT owner FROM offer_processes').fetchone()[0] == expected


def test_query_parameters_cannot_override_identity_and_requests_do_not_share_an_owner(client):
    for owner in ('alice@example.org', 'bob@example.org'):
        response = client.post('/processes?x_user=attacker@example.org', data={
            'customer': 'Testkunde', 'project_name': 'Getrennte Benutzer', 'offer_number': owner,
        }, headers={'X-User': owner}, follow_redirects=False)
        url = response.headers['location']
        assert client.get(url, headers={'X-User': owner}).status_code == 200
        assert client.get(url + '?x_user=' + owner, headers={'X-User': 'attacker@example.org'}).status_code == 404
    with client.app.state.database.connect() as connection:
        assert [row[0] for row in connection.execute('SELECT owner FROM offer_processes ORDER BY id')] == [
            'alice@example.org', 'bob@example.org',
        ]
