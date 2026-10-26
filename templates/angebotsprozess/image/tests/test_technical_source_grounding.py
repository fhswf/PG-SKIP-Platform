"""Keep component parameters and exclusions grounded through technical inputs."""
from io import BytesIO
import json
from pathlib import Path
import re

from app.config import Settings
from app.documents.extraction import extract_text
from app.documents.generation import initial_sections
from app.intelligence.analysis import analyze_requirements
from app.intelligence.technical import build_inputs


EXTERNAL = Path(__file__).parents[2] / 'testdata' / 'Beispiel 1' / 'Extern'


def test_real_example_component_context_and_exclusions_reach_technical_writer(tmp_path, monkeypatch):
    documents = [
        {'id': index, 'name': path.name, 'text': extract_text(path)}
        for index, path in enumerate(sorted(EXTERNAL.iterdir()), 1) if path.is_file()
    ]
    specification = next(document for document in documents if document['name'].endswith('.xlsx'))
    customer = next(document for document in documents if document['name'].endswith('.docx'))

    def source_line(document, marker):
        return next((number, line) for number, line in enumerate(document['text'].splitlines(), 1)
                    if marker in line)

    model_facts = {document['id']: [] for document in documents}

    def fact(document, marker, text, kind='Anforderung', category='Material'):
        number, _ = source_line(document, marker)
        model_facts[document['id']].append({
            'document_id': document['id'], 'category': category, 'text': text,
            'kind': kind, 'confidence': .95,
            'source_locator': f"{document['name']}, ZEILE {number}",
        })

    # The extraction model omits the subject, retaining only a parameter cell.
    for component in ('Grundplatte |', 'Pneumatische Spannmodule |'):
        _, line = source_line(specification, component)
        fact(specification, component, line.split('|')[-1].strip())
    # Model errors must not turn explicit customer exclusions into open/positive scope.
    fact(customer, 'Keine Alternativvarianten',
         'Offen: Alternativvarianten oder optionale Lieferpositionen.', 'Klärungspunkt')
    fact(customer, 'Versand, Reise und Montage',
         'Versand, Reise und Montage an unserem Standort sind Bestandteil der Anfrage.',
         category='Kaufmännische Anforderung')

    calls = []

    def model_response(http_request, **_):
        prompt = json.loads(http_request.data)['messages'][0]['content']
        document = next(document for document in documents if f"DATEI: {document['name']}" in prompt)
        calls.append(document['id'])
        body = {'choices': [{'message': {'content': json.dumps(model_facts[document['id']], ensure_ascii=False)}}]}
        return BytesIO(json.dumps(body, ensure_ascii=False).encode('utf-8'))

    monkeypatch.setattr('app.intelligence.analysis.request.urlopen', model_response)
    settings = Settings(tmp_path, tmp_path / 'test.db', 1024, 'alice',
                        'http://unused', 'test-api-key', 'chat-model')
    result = analyze_requirements(settings, documents)
    assert result.mode == 'LiteLLM'
    assert result.warning is None
    assert set(calls) == {document['id'] for document in documents}

    requirements = result.requirements
    assert len(requirements) == sum(len(facts) for facts in model_facts.values())
    assert all(item['confidence'] == .95 for item in requirements)
    dimensions = [item['text'] for item in requirements if '400 × 300 × 15' in item['text']]
    force = [item['text'] for item in requirements if re.search(r'1[.,]?000\s*N', item['text'])]
    assert dimensions and all('grundplatte' in text.casefold() for text in dimensions)
    assert force and all('spannmodul' in text.casefold() for text in force)

    alternatives = [item for item in requirements if 'alternativvarianten' in item['text'].casefold()]
    shipping = [item for item in requirements if 'versand' in item['text'].casefold()]
    assert alternatives and all(item['kind'] != 'Klärungspunkt' and 'keine' in item['text'].casefold()
                                for item in alternatives)
    assert shipping and all(item['kind'] != 'Klärungspunkt'
                            and re.search(r'\b(?:nicht|entfallen|ausgeschlossen)\b', item['text'], re.I)
                            for item in shipping)

    process = {'customer': 'Testkunde', 'project_name': 'Spannvorrichtung', 'language': 'de'}
    sections = {section['section_type']: section for section in initial_sections(
        process, [{**item, 'requirement_text': item['text']} for item in requirements],
    )}
    inputs = build_inputs(process, sections, [], [])
    technical = inputs['technical_requirements']
    for texts in (dimensions, force):
        assert any(text in technical for text in texts)
    assert any(item['text'] in technical for item in alternatives)
    assert any(item['text'] in technical for item in shipping)
