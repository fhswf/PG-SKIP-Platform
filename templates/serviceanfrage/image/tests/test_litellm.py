from dataclasses import replace
from io import BytesIO
from http.client import IncompleteRead
import json
from urllib.error import HTTPError, URLError

import pytest

from app.config import Settings, load_settings
from app.intelligence import analyze


def settings_for(tmp_path, **changes):
    return replace(Settings(tmp_path, tmp_path / 'test.db', 1024, 'alice',
                            'http://gateway:4000/v1/', 'test-key', 'mistral-small'), **changes)


def run(settings):
    return analyze(settings, 'Kunde', 'Ersatzteil', 'Artikelnummer P-100 benötigt',
                   [{'id': 1, 'original_name': 'Wissen.txt', 'extracted_text': 'Ersatzteil P-100: Seriennummer prüfen.'}],
                   [{'sku': 'P-100', 'description': 'Ventil', 'stock': 2, 'unit': 'Stk.'}])[0]


def test_gateway_receives_context_and_versioned_endpoint(tmp_path, monkeypatch):
    def respond(req, timeout):
        assert req.full_url == 'http://gateway:4000/v1/chat/completions'
        assert req.get_header('Authorization') == 'Bearer test-key'
        assert 0 < timeout <= 90
        payload = json.loads(req.data)
        assert payload['model'] == 'mistral-small'
        assert 'response_format' not in payload
        context = json.loads(payload['messages'][1]['content'])
        assert context['spare_part_ref'] == 'P-100'
        assert 'inventory_status' not in context
        assert context['rag_context'][0]['document_id'] == 1
        assert 'rule_classification' not in context
        assert 'rule_priority' not in context
        return BytesIO(json.dumps({'choices': [{'message': {'content': json.dumps({
            'category': 'Ersatzteil', 'priority': 'normal', 'response_text': 'Bitte Menge bestätigen.',
            'summary': 'Der Kunde benötigt das Ersatzteil P-100.', 'direct_solution': False,
        })}}]}).encode())
    monkeypatch.setattr('app.intelligence.request.urlopen', respond)
    result = run(settings_for(tmp_path))
    assert result.mode == 'LiteLLM + lokales RAG'
    assert result.response_text.startswith('Bitte Menge bestätigen.')
    assert 'Bestand 2 Stk.' in result.response_text
    assert result.direct_solution is False
    assert result.summary == 'Der Kunde benötigt das Ersatzteil P-100.'


@pytest.mark.parametrize('failure', ['offline', 'timeout', 'reset', 'truncated', 'unauthorized', 'empty_choices', 'invalid_json', 'invalid_content', 'invalid_boolean'])
def test_gateway_failures_keep_service_usable(tmp_path, monkeypatch, failure):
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
        content = {'invalid_json': 'not json', 'invalid_content': None,
                   'invalid_boolean': '{"response_text":"Antwort", "direct_solution":"false"}'}[failure]
        return BytesIO(json.dumps({'choices': [{'message': {'content': content}}]}).encode())
    monkeypatch.setattr('app.intelligence.request.urlopen', respond)
    result = run(settings_for(tmp_path))
    assert result.mode == 'Regelbasiert + lokales RAG'
    assert result.response_text
    assert result.warning


@pytest.mark.parametrize('changes', [{'litellm_enabled': False}, {'litellm_api_key': ''}, {'litellm_base_url': 'not-a-url'}])
def test_disabled_missing_or_invalid_config_never_calls_gateway(tmp_path, monkeypatch, changes):
    def unexpected(*args, **kwargs):
        pytest.fail('No gateway call expected')
    monkeypatch.setattr('app.intelligence.request.urlopen', unexpected)
    assert run(settings_for(tmp_path, **changes)).mode == 'Regelbasiert + lokales RAG'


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
