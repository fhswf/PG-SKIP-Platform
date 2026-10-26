from dataclasses import replace
from io import BytesIO
from http.client import IncompleteRead
import json
from urllib.error import HTTPError, URLError

import pytest

from app.config import Settings, load_settings
from app.intelligence.analysis import analyze_requirements


DOCUMENTS = [{'id': 1, 'name': 'Vorgaben.txt', 'text': 'Die Anlage muss sicher abschalten.'}]


def settings_for(tmp_path, **changes):
    return replace(Settings(tmp_path, tmp_path / 'test.db', 1024, 'alice',
                            'http://gateway:4000/v1/', 'test-key', 'mistral-small'), **changes)


def test_gateway_receives_document_and_versioned_endpoint(tmp_path, monkeypatch):
    def respond(req, timeout):
        assert req.full_url == 'http://gateway:4000/v1/chat/completions'
        assert req.get_header('Authorization') == 'Bearer test-key'
        payload = json.loads(req.data)
        assert payload['model'] == 'mistral-small'
        assert DOCUMENTS[0]['text'] in payload['messages'][0]['content']
        return BytesIO(json.dumps({'choices': [{'message': {'content': json.dumps([{
            'document_id': 1, 'category': 'Material', 'text': DOCUMENTS[0]['text'],
            'source_locator': 'Vorgaben.txt, ZEILE 1', 'confidence': .9, 'kind': 'Anforderung',
        }])}}]}).encode())
    monkeypatch.setattr('app.intelligence.analysis.request.urlopen', respond)
    result = analyze_requirements(settings_for(tmp_path), DOCUMENTS)
    assert result.mode == 'LiteLLM'
    assert result.requirements[0]['confidence'] == .9


@pytest.mark.parametrize('failure', ['offline', 'timeout', 'reset', 'truncated', 'unauthorized', 'empty_choices', 'invalid_json', 'invalid_content'])
def test_gateway_failures_keep_offer_workflow_usable(tmp_path, monkeypatch, failure):
    def respond(*args, **kwargs):
        if failure == 'offline':
            raise URLError('unavailable')
        if failure == 'timeout':
            raise TimeoutError()
        if failure == 'reset':
            raise ConnectionResetError('connection reset')
        if failure == 'truncated':
            raise IncompleteRead(b'{')
        if failure == 'unauthorized':
            raise HTTPError('http://gateway', 401, 'Unauthorized', {}, BytesIO(b''))
        if failure == 'empty_choices':
            return BytesIO(b'{"choices": []}')
        content = None if failure == 'invalid_content' else 'not json'
        return BytesIO(json.dumps({'choices': [{'message': {'content': content}}]}).encode())
    monkeypatch.setattr('app.intelligence.analysis.request.urlopen', respond)
    result = analyze_requirements(settings_for(tmp_path), DOCUMENTS)
    assert result.mode == 'Regelbasiert'
    assert result.requirements[0]['text'] == DOCUMENTS[0]['text']
    assert result.warning


@pytest.mark.parametrize('changes', [{'litellm_enabled': False}, {'litellm_api_key': ''}, {'litellm_base_url': 'not-a-url'}])
def test_disabled_missing_or_invalid_config_never_calls_gateway(tmp_path, monkeypatch, changes):
    def unexpected(*args, **kwargs):
        pytest.fail('No gateway call expected')
    monkeypatch.setattr('app.intelligence.analysis.request.urlopen', unexpected)
    assert analyze_requirements(settings_for(tmp_path, **changes), DOCUMENTS).mode == 'Regelbasiert'


def test_settings_preserve_explicit_deployment_configuration(monkeypatch):
    monkeypatch.setenv('LITELLM_BASE_URL', 'https://custom.example/proxy/v1/')
    monkeypatch.setenv('LITELLM_MODEL', 'existing-model')
    monkeypatch.setenv('LITELLM_API_KEY', 'test-key')
    monkeypatch.setenv('LITELLM_ENABLED', 'false')
    settings = load_settings()
    assert settings.litellm_completions_url == 'https://custom.example/proxy/v1/chat/completions'
    assert settings.litellm_model == 'existing-model'
    assert not settings.litellm_enabled
    for name in ('LITELLM_BASE_URL', 'LITELLM_MODEL', 'LITELLM_API_KEY', 'LITELLM_ENABLED'):
        monkeypatch.delenv(name)
    settings = load_settings()
    assert settings.litellm_model == 'mistral-small'
    assert settings.litellm_completions_url == 'http://litellm.litellm.svc.cluster.local:4000/v1/chat/completions'
    assert not settings.litellm_api_key
