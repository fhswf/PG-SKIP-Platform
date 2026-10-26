from dataclasses import replace
from email import policy
from email.parser import BytesParser
import json

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.intelligence import AnalysisResult
from app.main import create_app


CUSTOMER_TEXT = "Guten Tag, bitte senden Sie uns ein Foto der Kennzeichnung des betroffenen Spannmoduls."
INTERNAL_TEXT = "Anliegen: Spannfehler an einem von zwei Modulen.\nBekannte Angaben: 6 bar.\nOffen: Ausführungskennzeichnung.\nNächster Schritt: Kundenfoto zur Teilezuordnung prüfen."
ORIGINAL_REQUEST = "Ein Spannmodul spannt bei 6 bar unregelmäßig. Die Kennzeichnung ist unleserlich."


def settings_for(tmp_path, smtp_host="smtp.example.org"):
    return Settings(tmp_path, tmp_path / "service.db", 1024 * 1024, "alice@example.org",
                    "http://unused", "", "chat-model", smtp_host=smtp_host,
                    smtp_starttls=False, smtp_from="service@example.org")


@pytest.fixture
def client(tmp_path, monkeypatch):
    sent = []

    class FakeSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def ehlo(self):
            pass

        def send_message(self, message):
            sent.append(message)

    def analyze(_settings, _customer, _subject, _text, documents, _inventory):
        context = [{"document_id": documents[0]["id"], "score": 0.8, "excerpt": "Spannmodul: Kennzeichnung vor Teilezuordnung prüfen."}] if documents else []
        return (AnalysisResult("Störung", "normal", "", CUSTOMER_TEXT, "LiteLLM + lokales RAG", "", False,
                               "Ein Spannmodul spannt bei 6 bar unregelmäßig.", INTERNAL_TEXT),
                context, "nicht erforderlich", "Keine Bestandsprüfung erforderlich")

    monkeypatch.setattr("app.main.smtplib.SMTP", FakeSMTP)
    monkeypatch.setattr("app.main.analyze", analyze)
    with TestClient(create_app(settings_for(tmp_path))) as test_client:
        test_client.app.state.test_sent_messages = sent
        yield test_client


def create_analyzed_request(client):
    created = client.post("/requests", data={
        "customer_name": "Demo Gehäusetechnik", "customer_email": "kunde@example.org",
        "subject": "Spannmodul prüfen", "request_text": ORIGINAL_REQUEST,
    }, follow_redirects=False)
    assert created.status_code == 303
    url = created.headers["location"]
    assert client.post(url + "/analyze", follow_redirects=False).status_code == 303
    return url


def review_data(intent="inquire", **changes):
    return {"category": "Störung", "priority": "normal", "response_text": CUSTOMER_TEXT,
            "internal_note": INTERNAL_TEXT, "action_type": "Support-Ticket", "intent": intent, **changes}


def rows(client, url):
    request_id = int(url.rsplit("/", 1)[-1])
    with client.app.state.database.connect() as connection:
        item = dict(connection.execute("SELECT * FROM service_requests WHERE id=?", (request_id,)).fetchone())
        actions = [dict(row) for row in connection.execute("SELECT * FROM service_actions WHERE service_request_id=? ORDER BY id", (request_id,))]
    return item, actions


def test_model_internal_draft_is_persisted_and_edited_handover_stays_separate_from_customer_text(client):
    url = create_analyzed_request(client)
    item, actions = rows(client, url)
    assert item["internal_note"] == INTERNAL_TEXT
    assert item["response_text"] == CUSTOMER_TEXT
    assert not actions
    page = client.get(url)
    assert item["processing_method"] == "delegate"
    assert INTERNAL_TEXT in page.text
    chosen = client.post(url + "/processing", data={"processing_method": "delegate", "category": "Störung", "priority": "normal", "action_type": "Support-Ticket"})
    assert INTERNAL_TEXT in chosen.text

    edited_note = "Interne Technik: Kundenfoto der Kennzeichnung prüfen; Ursache weiterhin unbestätigt."
    delegated = client.post(url + "/review", data=review_data("delegate", internal_note=edited_note), follow_redirects=False)
    assert delegated.status_code == 303
    item, actions = rows(client, url)
    payload = json.loads(actions[0]["payload"])
    assert item["internal_note"] == edited_note
    assert payload["internal_note"] == edited_note
    assert payload["body"] == edited_note
    assert payload["customer_response"] == CUSTOMER_TEXT
    assert item["status"] == "Aktion erstellt"
    assert not client.app.state.test_sent_messages


def test_customer_question_prepares_only_customer_content_without_resolving_or_sending_and_deduplicates(client):
    url = create_analyzed_request(client)
    for _ in range(2):
        prepared = client.post(url + "/review", data=review_data(), follow_redirects=False)
        assert prepared.status_code == 303
    item, actions = rows(client, url)
    assert item["status"] == "Rückfrage offen"
    assert item["direct_solution"] == 0
    assert item["resolved_at"] is None
    assert item["resolution_sent_at"] is None
    assert len(actions) == 1
    assert actions[0]["status"] == "Versandbereit"
    payload = json.loads(actions[0]["payload"])
    assert payload["inquiry"] is True
    assert not payload.get("resolution")
    assert payload["body"] == CUSTOMER_TEXT
    assert payload["internal_note"] == ""
    assert INTERNAL_TEXT not in json.dumps(payload, ensure_ascii=False)
    download = client.get(f'{url}/actions/{actions[0]["id"]}/download')
    assert download.status_code == 200
    message = BytesParser(policy=policy.default).parsebytes(download.content)
    assert message["To"] == "kunde@example.org"
    assert message.get_content().strip() == CUSTOMER_TEXT
    assert INTERNAL_TEXT not in message.get_content()
    assert not client.app.state.test_sent_messages


def test_updated_question_replaces_previous_draft_and_old_draft_cannot_be_sent(client):
    url = create_analyzed_request(client)
    assert client.post(url + "/review", data=review_data(), follow_redirects=False).status_code == 303
    old_action = rows(client, url)[1][0]
    edited_question = "Guten Tag, bitte senden Sie uns ein Foto der unleserlichen Kennzeichnung und des Moduls."
    assert client.post(url + "/review", data=review_data(response_text=edited_question), follow_redirects=False).status_code == 303
    item, actions = rows(client, url)
    assert item["status"] == "Rückfrage offen"
    assert [action["status"] for action in actions] == ["Ersetzt", "Versandbereit"]
    assert json.loads(actions[1]["payload"])["body"] == edited_question
    assert client.post(f'{url}/actions/{old_action["id"]}/send').status_code == 409
    assert not client.app.state.test_sent_messages


def test_sending_question_once_keeps_request_open_and_is_owner_scoped(client):
    url = create_analyzed_request(client)
    assert client.post(url + "/review", data=review_data(), follow_redirects=False).status_code == 303
    action = rows(client, url)[1][0]
    send_url = f'{url}/actions/{action["id"]}/send'
    assert client.post(send_url, headers={"X-User": "other@example.org"}).status_code == 404
    assert client.post(send_url, follow_redirects=False).status_code == 303
    item, actions = rows(client, url)
    assert item["status"] == "Rückfrage offen"
    assert item["resolved_at"] is None
    assert item["resolution_sent_at"] is None
    assert actions[0]["status"] == "Versendet"
    assert len(client.app.state.test_sent_messages) == 1
    message = client.app.state.test_sent_messages[0]
    assert message.get_content().strip() == CUSTOMER_TEXT
    assert INTERNAL_TEXT not in message.get_content()
    assert client.post(send_url).status_code == 409
    assert len(client.app.state.test_sent_messages) == 1


def test_saving_pending_question_updates_customer_email_but_keeps_sent_history_unchanged(client):
    url = create_analyzed_request(client)
    assert client.post(url + "/review", data=review_data(), follow_redirects=False).status_code == 303
    action = rows(client, url)[1][0]
    edited_customer_text = "Guten Tag, bitte senden Sie ein lesbares Foto der Modulkennzeichnung und nennen Sie die Seriennummer."
    edited_internal_note = "Nur intern: Das Technikteam soll nach Eingang des Fotos die Teilezuordnung prüfen."
    saved = client.post(url + "/review", data=review_data("save", response_text=edited_customer_text,
                                                        internal_note=edited_internal_note), follow_redirects=False)
    assert saved.status_code == 303
    item, actions = rows(client, url)
    assert item["status"] == "Rückfrage offen"
    assert item["internal_note"] == edited_internal_note
    assert len(actions) == 1
    pending_payload = json.loads(actions[0]["payload"])
    assert pending_payload["body"] == edited_customer_text
    assert pending_payload["internal_note"] == ""
    assert edited_internal_note not in json.dumps(pending_payload, ensure_ascii=False)
    download = client.get(f'{url}/actions/{action["id"]}/download')
    message = BytesParser(policy=policy.default).parsebytes(download.content)
    assert message.get_content().strip() == edited_customer_text
    assert edited_internal_note not in message.get_content()

    assert client.post(f'{url}/actions/{action["id"]}/send', follow_redirects=False).status_code == 303
    assert len(client.app.state.test_sent_messages) == 1
    assert client.app.state.test_sent_messages[0].get_content().strip() == edited_customer_text
    sent_action = rows(client, url)[1][0]
    assert sent_action["status"] == "Versendet"
    changed_after_send = client.post(url + "/review", data=review_data("save", response_text="Ein nachträglich geänderter Kundenentwurf.",
                                                                      internal_note="Neue interne Einschätzung nach dem Versand."), follow_redirects=False)
    assert changed_after_send.status_code == 303
    assert rows(client, url)[1][0] == sent_action
    assert json.loads(sent_action["payload"])["body"] == edited_customer_text
    assert len(client.app.state.test_sent_messages) == 1


def test_new_customer_information_preserves_history_and_requires_fresh_analysis(client):
    assert client.post("/knowledge", files={"file": ("spannmodul.txt", b"Spannmodul: Kennzeichnung vor Teilezuordnung pruefen.", "text/plain")}, follow_redirects=False).status_code == 303
    url = create_analyzed_request(client)
    assert client.post(url + "/review", data=review_data("delegate"), follow_redirects=False).status_code == 303
    original_action = rows(client, url)[1][0]
    assert client.post(url + "/review", data=review_data(), follow_redirects=False).status_code == 303
    before, _ = rows(client, url)
    request_id = before["id"]
    with client.app.state.database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM rag_matches WHERE service_request_id=?", (request_id,)).fetchone()[0] == 1

    answer = "Das Foto zeigt die Kennzeichnung SP-120; betroffen ist nur das rechte Spannmodul."
    accepted = client.post(url + "/customer-reply", data={"customer_reply": answer}, follow_redirects=False)
    assert accepted.status_code == 303
    item, actions = rows(client, url)
    assert item["request_text"].startswith(ORIGINAL_REQUEST)
    assert answer in item["request_text"]
    assert "Ergänzende Kundenangaben" in item["request_text"]
    assert "Kundenrückfrage vom" in item["request_text"]
    assert CUSTOMER_TEXT in item["request_text"]
    assert item["status"] == "Erfasst"
    assert item["analysis_summary"] == ""
    assert item["internal_note"] == ""
    for field in ("category", "priority", "spare_part_ref", "inventory_status", "inventory_detail", "response_text", "analysis_mode", "analysis_warning"):
        assert item[field] is None
    assert item["direct_solution"] == 0
    assert actions[0] == original_action
    assert actions[1]["status"] == "Ersetzt"
    with client.app.state.database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM rag_matches WHERE service_request_id=?", (request_id,)).fetchone()[0] == 0
    assert client.post(f'{url}/actions/{actions[1]["id"]}/send').status_code == 409
    assert client.post(url + "/analyze", follow_redirects=False).status_code == 303
    assert rows(client, url)[0]["status"] == "Antwortentwurf"
    assert not client.app.state.test_sent_messages


def test_inquiry_and_customer_reply_cannot_access_another_owners_request(client):
    url = create_analyzed_request(client)
    before = rows(client, url)
    assert client.post(url + "/review", data=review_data(), headers={"X-User": "other@example.org"}).status_code == 404
    assert client.post(url + "/customer-reply", data={"customer_reply": "Neue Angaben vom Kunden."}, headers={"X-User": "other@example.org"}).status_code == 404
    assert rows(client, url) == before


def test_closed_request_cannot_be_reopened_by_question_or_added_customer_information(client):
    url = create_analyzed_request(client)
    assert client.post(url + "/review", data=review_data("complete"), follow_redirects=False).status_code == 303
    before = rows(client, url)
    assert before[0]["status"] == "Gelöst"
    assert client.post(url + "/review", data=review_data()).status_code == 409
    assert client.post(url + "/customer-reply", data={"customer_reply": "Neue Angaben vom Kunden."}).status_code == 409
    assert rows(client, url) == before
    assert not client.app.state.test_sent_messages


def test_missing_smtp_keeps_question_draft_available_without_sending(tmp_path, monkeypatch):
    monkeypatch.setattr("app.main.analyze", lambda *args: (
        AnalysisResult("Störung", "normal", "", CUSTOMER_TEXT, "LiteLLM + lokales RAG", "", False, "Spannfehler.", INTERNAL_TEXT),
        [], "nicht erforderlich", "Keine Bestandsprüfung erforderlich"))

    def unexpected_smtp(*args, **kwargs):
        pytest.fail("A disabled SMTP configuration must never invoke the transport")

    monkeypatch.setattr("app.main.smtplib.SMTP", unexpected_smtp)
    with TestClient(create_app(replace(settings_for(tmp_path), smtp_host=""))) as local_client:
        url = create_analyzed_request(local_client)
        assert local_client.post(url + "/review", data=review_data(), follow_redirects=False).status_code == 303
        before = rows(local_client, url)
        action = before[1][0]
        assert local_client.post(f'{url}/actions/{action["id"]}/send').status_code == 409
        assert rows(local_client, url) == before
        assert local_client.get(f'{url}/actions/{action["id"]}/download').status_code == 200
