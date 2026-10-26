"""Technical prose is generated on writes and reused by previews and downloads."""
from copy import deepcopy
import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import now
from app.main import create_app
from test_structured_workflow import (
    artifact, client, context, paragraphs, run_example, selection_payload,
)


@pytest.fixture
def generated(monkeypatch):
    calls = []

    def generate(settings, inputs):
        calls.append(deepcopy(inputs))
        return {
            "mode": "LiteLLM",
            "paragraphs": [f"LLM-Absatz {len(calls)}: Die abgestimmte technische Ausführung umfasst den ausgewählten Lieferumfang."],
            "warning": None,
        }

    monkeypatch.setattr("app.intelligence.technical.generate_description", generate)
    return calls


def section_rows(client, pid):
    with client.app.state.database.connect() as connection:
        return {row["section_type"]: dict(row) for row in connection.execute(
            "SELECT * FROM draft_sections WHERE process_id=?", (pid,)
        )}


def description(client, pid):
    with client.app.state.database.connect() as connection:
        row = connection.execute("SELECT payload FROM technical_descriptions WHERE process_id=?", (pid,)).fetchone()
        return json.loads(row["payload"])


def technical_text(client, url, pid):
    document = artifact(client, pid, "Technische Beschreibung")
    response = client.get(f"{url}/artifacts/{document['id']}")
    assert response.status_code == 200
    return paragraphs(response)


def text_draft(client):
    response = client.post("/processes", data={
        "customer": "Prüfkunde", "project_name": "Manuelle Werkstückaufnahme", "offer_number": "TECH-001",
    }, follow_redirects=False)
    url = response.headers["location"]
    pid = int(url.rsplit("/", 1)[-1])
    # Technical prose also works before current calculation data is available.
    with client.app.state.database.connect() as connection:
        stamp = now()
        connection.execute("UPDATE offer_processes SET status='Anforderungen freigegeben' WHERE id=?", (pid,))
        connection.execute(
            "INSERT INTO requirements(process_id,category,requirement_text,source_locator,approved,created_at,updated_at) "
            "VALUES(?,?,?,?,1,?,?)",
            (pid, "Material", "Die Vorrichtung besitzt eine manuelle Werkstückaufnahme.", "Lastenheft, Abschnitt Ausführung", stamp, stamp),
        )
    assert client.post(url + "/generate", follow_redirects=False).status_code == 303
    return url, pid


def test_automatic_processing_generates_final_scope_once_and_downloads_reuse_it(client, generated):
    url, pid = run_example(client)
    assert len(generated) == 1
    facts = generated[0]
    assert facts["technical_execution"]
    assert any(item["description"] == "Grundplatte 400 x 300" for item in facts["selected_scope"])
    assert any(item["description"] == "Pneumatisches Spannmodul" and item["quantity"] == "2"
               for item in facts["selected_scope"])
    assert len(facts["selected_scope"]) == 5  # Selected catalog BOM exists before the model is called.
    original_sections = section_rows(client, pid)
    assert facts["technical_requirements"] == original_sections["material"]["content"]
    prose = description(client, pid)
    assert prose["mode"] == "LiteLLM"
    assert prose["paragraphs"][0] not in original_sections["material"]["content"]

    for _ in range(2):
        page = client.get(url)
        assert page.status_code == 200 and "Mit LLM formuliert." not in page.text
        assert client.get(url + "/status").status_code == 200
        text = technical_text(client, url, pid)
        assert text.count(prose["paragraphs"][0]) == 1
        assert not any(plan["concept"] in text for plan in facts["technical_execution"] if plan["concept"])
        for kind in ("Angebot", "Materialvorschlag"):
            document = artifact(client, pid, kind)
            assert client.get(f"{url}/artifacts/{document['id']}").status_code == 200
    assert len(generated) == 1
    assert section_rows(client, pid) == original_sections


def test_generation_and_edits_keep_source_text_separate_from_model_prose(client, generated):
    url, pid = text_draft(client)
    assert len(generated) == 1
    original = section_rows(client, pid)
    assert generated[0]["technical_requirements"] == original["material"]["content"]
    assert description(client, pid)["paragraphs"][0] in technical_text(client, url, pid)
    assert "Die Vorrichtung besitzt eine manuelle Werkstückaufnahme." not in technical_text(client, url, pid)

    revised = "Fachlich bearbeitete Grundlage: Das Werkstück wird über eine mechanische Aufnahme positioniert."
    response = client.post(f"{url}/sections/{original['material']['id']}", data={
        "title": "Material", "content": revised,
    }, follow_redirects=False)
    assert response.status_code == 303
    assert len(generated) == 2 and generated[-1]["technical_requirements"] == revised
    assert section_rows(client, pid)["material"]["content"] == revised
    text = technical_text(client, url, pid)
    assert description(client, pid)["paragraphs"][0] in text
    assert revised not in text

    assert client.post(f"{url}/sections/{original['commercial']['id']}", data={
        "title": "Kaufmännische Bedingungen", "content": "Der Zahlungsplan wird separat vereinbart.",
    }, follow_redirects=False).status_code == 303
    assert len(generated) == 2  # Commercial changes are irrelevant to the technical prose.
    provision = "Der Kunde stellt den vorhandenen Arbeitstisch bereit."
    assert client.post(f"{url}/sections/{original['customer']['id']}", data={
        "title": "Kundenseitige Leistungen", "content": provision,
    }, follow_redirects=False).status_code == 303
    assert len(generated) == 3
    assert generated[-1]["customer_provisions_and_exclusions"] == provision
    assert section_rows(client, pid)["material"]["content"] == revised


def test_changed_catalog_scope_rewrites_description_and_keeps_exact_quote(client, generated):
    url, pid = run_example(client)
    first = description(client, pid)["paragraphs"][0]
    assert client.post(url + "/structured-calculation", data=selection_payload("2"), follow_redirects=False).status_code == 303
    assert len(generated) == 2
    assert any(item["description"] == "Pneumatisches Spannmodul" and item["quantity"] == "4"
               for item in generated[-1]["selected_scope"])
    text = technical_text(client, url, pid)
    assert description(client, pid)["paragraphs"][0] in text and first not in text
    assert str(context(client, pid)["calculation"]["sales_price"]) == "3139.20"
    assert client.post(url + "/structured-calculation", data=selection_payload("2"), follow_redirects=False).status_code == 303
    assert len(generated) == 2


def test_removed_manual_material_routes_leave_catalog_quote_and_description_unchanged(client, generated):
    url, pid = run_example(client)
    original = description(client, pid)
    for endpoint in ("/bom", "/bom/1", "/bom/1/delete"):
        assert client.post(url + endpoint, data={"quantity": "2", "unit_price": "25"}, follow_redirects=False).status_code == 404
    assert len(generated) == 1
    assert description(client, pid) == original
    assert str(context(client, pid)["calculation"]["sales_price"]) == "1749.60"


def test_explicit_regeneration_is_owner_scoped_and_rejects_running_work(client, generated):
    url, pid = text_draft(client)
    endpoint = url + "/technical-description"
    assert client.post(endpoint, headers={"X-User": "bob"}, follow_redirects=False).status_code == 404
    assert len(generated) == 1
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE offer_processes SET status='Analyse läuft' WHERE id=?", (pid,))
    assert client.post(endpoint, follow_redirects=False).status_code == 409
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE offer_processes SET status='Entwurf erstellt' WHERE id=?", (pid,))
        stamp = now()
        job_id = connection.execute(
            "INSERT INTO jobs(process_id,job_type,status,created_at,updated_at) VALUES(?,'price_explanation','running',?,?)",
            (pid, stamp, stamp),
        ).lastrowid
    assert client.post(endpoint, follow_redirects=False).status_code == 409
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE jobs SET status='completed' WHERE id=?", (job_id,))
    response = client.post(endpoint, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == url + "?offer_view=documents#offer"
    assert len(generated) == 2  # Explicit retry replaces an otherwise current cached version.
    assert description(client, pid)["paragraphs"][0] in technical_text(client, url, pid)


def test_rule_fallback_preserves_technical_export_when_llm_is_disabled(client):
    url, pid = run_example(client)
    cached = description(client, pid)
    assert cached["mode"] == "Regelbasiert" and cached["warning"]
    text = technical_text(client, url, pid)
    assert "Pneumatische Tisch-Spannvorrichtung" in text
    assert "Technische Ausführung" in text
    assert "LLM-Absatz" not in text
    page = client.get(url)
    assert cached["warning"] in page.text
    assert url + "/technical-description" not in page.text  # No unusable retry while disabled.


def test_configured_model_can_retry_fallback_from_document_card(tmp_path, monkeypatch):
    monkeypatch.setattr("app.intelligence.technical.generate_description", lambda *_: {
        "mode": "Regelbasiert", "paragraphs": [], "warning": "Das Modell ist vorübergehend nicht erreichbar.",
    })
    settings = Settings(tmp_path, tmp_path / "test.db", 2 * 1024 * 1024, "alice",
                        "http://unused", "test-api-key", "chat-model")
    with TestClient(create_app(settings)) as client:
        url, pid = text_draft(client)
        page = client.get(url).text
        assert f'action="{url}/technical-description"' in page
        assert "Mit LLM formulieren" in page
        assert "Das Modell ist vorübergehend nicht erreichbar." in page
        paragraph = "Die angebotene Vorrichtung positioniert das Werkstück in einer mechanischen Aufnahme."
        monkeypatch.setattr("app.intelligence.technical.generate_description", lambda *_: {
            "mode": "LiteLLM", "paragraphs": [paragraph], "warning": None,
        })
        assert client.post(url + "/technical-description", follow_redirects=False).status_code == 303
        page = client.get(url).text
        assert "Mit LLM formuliert." not in page
        assert f'action="{url}/technical-description"' not in page
        assert paragraph in technical_text(client, url, pid)
