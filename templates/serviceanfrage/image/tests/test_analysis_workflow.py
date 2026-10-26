import json
import sqlite3

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.intelligence import AnalysisResult
from app.main import create_app


OWNER = "service@example.org"
SUMMARY = "Der Kunde meldet einen Ausfall der Hydraulik und benötigt technische Unterstützung."
STAMP = "2026-10-19T10:00:00+00:00"


def settings_for(tmp_path):
    return Settings(tmp_path, tmp_path / "service.db", 1024 * 1024, OWNER, "http://unused", "", "chat-model")


def analysis_result(summary=SUMMARY, response="Bitte teilen Sie uns die genaue Fehlermeldung mit.", documents=()):
    context = [{"document_id": documents[0]["id"], "score": 0.9, "excerpt": "Gespeicherte Quelle zur Hydraulik."}] if documents else []
    return (AnalysisResult("Störung", "hoch", "", response, "LiteLLM + lokales RAG", "", False, summary,
                           internal_note="Hydraulikausfall intern fachlich prüfen."),
            context, "nicht erforderlich", "Keine Ersatzteilbestandsprüfung erforderlich")


@pytest.fixture
def client(tmp_path, monkeypatch):
    def analyze(_settings, _customer, _subject, _text, documents, _inventory):
        return analysis_result(documents=documents)
    monkeypatch.setattr("app.main.analyze", analyze)
    with TestClient(create_app(settings_for(tmp_path))) as test_client:
        yield test_client


def create_request(client):
    response = client.post("/requests", data={
        "customer_name": "Muster GmbH", "customer_email": "kunde@example.org", "subject": "Hydraulik ausgefallen",
        "request_text": "Die Hydraulik unserer Anlage ist ausgefallen. Bitte unterstützen Sie uns.",
    }, follow_redirects=False)
    assert response.status_code == 303
    return response.headers["location"]


def request_row(client, url):
    with client.app.state.database.connect() as connection:
        return dict(connection.execute("SELECT * FROM service_requests WHERE id=?", (int(url.rsplit("/", 1)[-1]),)).fetchone())


def review_data(intent="save", **changes):
    return {"category": "Störung", "priority": "hoch", "response_text": "Fachlich geprüfte Kundenantwort zur Hydraulik.",
            "intent": intent, "action_type": "Support-Ticket", **changes}


def test_analysis_summary_is_persisted_and_shown_in_review(client):
    url = create_request(client)
    analyzed = client.post(url + "/analyze", follow_redirects=False)
    assert analyzed.status_code == 303
    assert analyzed.headers["location"] == url + "#resolution"
    item = request_row(client, url)
    assert item["analysis_summary"] == SUMMARY
    assert item["analysis_mode"] == "LiteLLM + lokales RAG"
    assert item["status"] == "Antwortentwurf"
    assert item["processing_method"] == "delegate"
    assert item["selected_action"] == "Support-Ticket"
    page = client.get(url)
    assert page.status_code == 200
    assert SUMMARY in page.text
    assert 'class="request-summary"' in page.text


def test_reanalysis_requires_explicit_replacement_of_an_existing_draft(client, monkeypatch):
    calls = []
    def analyze(*args):
        calls.append(args)
        return analysis_result(summary=f"Analyse Nummer {len(calls)}.", response=f"Antwort aus Analyse Nummer {len(calls)}.")
    monkeypatch.setattr("app.main.analyze", analyze)
    url = create_request(client)
    assert client.post(url + "/analyze", follow_redirects=False).status_code == 303
    assert client.post(url + "/review", data=review_data(), follow_redirects=False).status_code == 303
    saved = request_row(client, url)

    for data in ({}, {"replace": "false"}):
        assert client.post(url + "/analyze", data=data).status_code == 409
        assert request_row(client, url) == saved
    assert len(calls) == 1

    replaced = client.post(url + "/analyze", data={"replace": "true"}, follow_redirects=False)
    assert replaced.status_code == 303
    assert len(calls) == 2
    item = request_row(client, url)
    assert item["status"] == "Antwortentwurf"
    assert item["analysis_summary"] == "Analyse Nummer 2."
    assert item["response_text"] == "Antwort aus Analyse Nummer 2."


def test_reanalysis_stays_locked_after_release_forwarding_or_completion(client, monkeypatch):
    for intent, expected_status in (("follow_up", "Freigegeben"), ("delegate", "Aktion erstellt"), ("complete", "Gelöst")):
        url = create_request(client)
        assert client.post(url + "/analyze", follow_redirects=False).status_code == 303
        assert client.post(url + "/review", data=review_data(intent), follow_redirects=False).status_code == 303
        before = request_row(client, url)
        assert before["status"] == expected_status
        with monkeypatch.context() as patch:
            def unexpected(*args):
                pytest.fail("A released request must not invoke a new analysis")
            patch.setattr("app.main.analyze", unexpected)
            assert client.post(url + "/analyze", data={"replace": "true"}).status_code == 409
        assert request_row(client, url) == before


def assert_concurrent_change_is_preserved(client, monkeypatch, changed_table):
    database = client.app.state.database
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO knowledge_documents(owner, original_name, stored_name, media_type, sha256, extracted_text, extraction_status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (OWNER, "hydraulik.txt", "stored.txt", "text/plain", "original-sha", "Hydraulik: Fehlermeldung erfragen.", "Extrahiert", STAMP),
        )
        connection.execute(
            "INSERT INTO inventory_items(owner, sku, description, stock, unit, source_name, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (OWNER, "P-100", "Dichtung", 0, "Stk.", "bestand.csv", STAMP),
        )
    url = create_request(client)
    request_id = int(url.rsplit("/", 1)[-1])
    assert client.post(url + "/analyze", follow_redirects=False).status_code == 303
    assert client.post(url + "/review", data=review_data(), follow_redirects=False).status_code == 303
    expected = request_row(client, url)
    with database.connect() as connection:
        matches = [dict(row) for row in connection.execute("SELECT * FROM rag_matches WHERE service_request_id=?", (request_id,))]
        completed_analyses = connection.execute("SELECT COUNT(*) FROM audit_events WHERE service_request_id=? AND action='Anfrage analysiert'", (request_id,)).fetchone()[0]
    assert matches

    def mutate_during_analysis(*args):
        # This independent connection simulates a committed edit while the
        # external model request is in flight, without relying on timing.
        with database.connect() as connection:
            if changed_table == "request":
                connection.execute("UPDATE service_requests SET request_text=?, response_text=? WHERE id=?",
                                   ("Zwischenzeitlich ergänzte Kundenanfrage.", "Parallel bearbeitete Kundenantwort.", request_id))
                expected.update(request_text="Zwischenzeitlich ergänzte Kundenanfrage.", response_text="Parallel bearbeitete Kundenantwort.")
            elif changed_table == "knowledge":
                connection.execute("UPDATE knowledge_documents SET extracted_text=? WHERE owner=?", ("Geänderte Hydraulik-Unterlage.", OWNER))
            else:
                connection.execute("UPDATE inventory_items SET stock=9 WHERE owner=?", (OWNER,))
        return analysis_result(summary="Veraltetes Analyseergebnis.", response="Dieser neue Text darf nicht gespeichert werden.")

    monkeypatch.setattr("app.main.analyze", mutate_during_analysis)
    rejected = client.post(url + "/analyze", data={"replace": "true"})
    assert rejected.status_code == 409
    assert "während der Analyse geändert" in rejected.json()["detail"]
    assert request_row(client, url) == expected
    with database.connect() as connection:
        assert [dict(row) for row in connection.execute("SELECT * FROM rag_matches WHERE service_request_id=?", (request_id,))] == matches
        assert connection.execute("SELECT COUNT(*) FROM audit_events WHERE service_request_id=? AND action='Anfrage analysiert'", (request_id,)).fetchone()[0] == completed_analyses
        if changed_table == "knowledge":
            assert connection.execute("SELECT extracted_text FROM knowledge_documents WHERE owner=?", (OWNER,)).fetchone()[0] == "Geänderte Hydraulik-Unterlage."
        elif changed_table == "inventory":
            assert connection.execute("SELECT stock FROM inventory_items WHERE owner=?", (OWNER,)).fetchone()[0] == 9


def test_request_edit_during_analysis_rejects_the_stale_result(client, monkeypatch):
    assert_concurrent_change_is_preserved(client, monkeypatch, "request")


def test_knowledge_edit_during_analysis_rejects_the_stale_result(client, monkeypatch):
    assert_concurrent_change_is_preserved(client, monkeypatch, "knowledge")


def test_inventory_edit_during_analysis_rejects_the_stale_result(client, monkeypatch):
    assert_concurrent_change_is_preserved(client, monkeypatch, "inventory")


def test_saving_forwarded_draft_preserves_action_status_and_existing_action(client):
    url = create_request(client)
    assert client.post(url + "/analyze", follow_redirects=False).status_code == 303
    assert client.post(url + "/review", data=review_data("delegate"), follow_redirects=False).status_code == 303
    request_id = int(url.rsplit("/", 1)[-1])
    with client.app.state.database.connect() as connection:
        existing_actions = [dict(row) for row in connection.execute("SELECT * FROM service_actions WHERE service_request_id=?", (request_id,))]
    assert len(existing_actions) == 1

    saved = client.post(url + "/review", data=review_data(response_text="Nach der Weitergabe ergänzte Kundenantwort."), follow_redirects=False)
    assert saved.status_code == 303
    item = request_row(client, url)
    assert item["status"] == "Aktion erstellt"
    assert item["response_text"] == "Nach der Weitergabe ergänzte Kundenantwort."
    with client.app.state.database.connect() as connection:
        assert [dict(row) for row in connection.execute("SELECT * FROM service_actions WHERE service_request_id=?", (request_id,))] == existing_actions


def test_database_without_analysis_summary_migrates_without_losing_requests_or_actions(tmp_path):
    settings = settings_for(tmp_path)
    with sqlite3.connect(settings.database_path) as connection:
        connection.row_factory = sqlite3.Row
        connection.executescript("""
            CREATE TABLE service_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL,
                customer_name TEXT NOT NULL, customer_email TEXT NOT NULL,
                subject TEXT NOT NULL, request_text TEXT NOT NULL,
                category TEXT, priority TEXT, spare_part_ref TEXT,
                inventory_status TEXT, inventory_detail TEXT, response_text TEXT,
                analysis_mode TEXT, analysis_warning TEXT,
                direct_solution INTEGER NOT NULL DEFAULT 1, resolved_at TEXT,
                resolution_sent_at TEXT, status TEXT NOT NULL DEFAULT 'Erfasst',
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE service_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                service_request_id INTEGER NOT NULL REFERENCES service_requests(id) ON DELETE CASCADE,
                action_type TEXT NOT NULL, status TEXT NOT NULL,
                payload TEXT NOT NULL, created_at TEXT NOT NULL
            );
        """)
        connection.execute(
            "INSERT INTO service_requests(id, owner, customer_name, customer_email, subject, request_text, category, priority, response_text, analysis_mode, analysis_warning, direct_solution, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (17, OWNER, "Bestandskunde", "alt@example.org", "Historische Anfrage", "Historische Kundenanfrage zur Hydraulik.", "Störung", "normal", "Bereits geprüfte historische Kundenantwort.", "Regelbasiert + lokales RAG", "Historischer Hinweis", 0, "Aktion erstellt", STAMP, STAMP),
        )
        connection.execute(
            "INSERT INTO service_actions(id, service_request_id, action_type, status, payload, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (23, 17, "Support-Ticket", "Entwurf", json.dumps({"body": "Historischer Tickettext.", "internal_note": "Bisherige Notiz"}), STAMP),
        )
        old_request = dict(connection.execute("SELECT * FROM service_requests WHERE id=17").fetchone())
        old_action = dict(connection.execute("SELECT * FROM service_actions WHERE id=23").fetchone())

    with TestClient(create_app(settings)) as client:
        # Repeating startup migration must also remain safe for existing data.
        client.app.state.database.initialize()
        with client.app.state.database.connect() as connection:
            migrated = dict(connection.execute("SELECT * FROM service_requests WHERE id=17").fetchone())
            assert migrated.pop("analysis_summary") == ""
            assert migrated.pop("internal_note") == ""
            assert migrated.pop("recommended_action") == ""
            assert migrated.pop("selected_action") == ""
            assert migrated.pop("processing_method") == ""
            assert migrated.pop("inquiry_text") == ""
            assert migrated.pop("material_items") == "[]"
            assert migrated.pop("erp_orders") == "{}"
            assert migrated.pop("inquiry_needed") is None
            assert migrated.pop("inquiry_reason") == ""
            assert migrated == old_request
            assert dict(connection.execute("SELECT * FROM service_actions WHERE id=23").fetchone()) == old_action
        page = client.get("/requests/17")
        assert page.status_code == 200
        assert "Historische Kundenanfrage zur Hydraulik." in page.text
        chosen = client.post("/requests/17/processing", data={"processing_method": "complete", "category": "Störung", "priority": "normal", "action_type": "Support-Ticket"})
        assert "Bereits geprüfte historische Kundenantwort." in chosen.text
