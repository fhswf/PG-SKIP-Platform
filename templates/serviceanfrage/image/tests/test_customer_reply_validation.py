from html import unescape

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.intelligence import AnalysisResult
from app.main import create_app


REQUEST_TEXT = "Ein Spannmodul spannt bei 6 bar unregelmäßig. Die Kennzeichnung ist unleserlich."
CUSTOMER_TEXT = "Guten Tag, ist die Kennzeichnung des betroffenen Spannmoduls jetzt lesbar?"
INTERNAL_TEXT = "Kennzeichnung fehlt. Kundenrückmeldung abwarten und anschließend Teilezuordnung prüfen."


@pytest.fixture
def client(tmp_path, monkeypatch):
    analysis_calls = []

    def analyze(_settings, _customer, _subject, text, documents, _inventory):
        analysis_calls.append(text)
        context = [{"document_id": documents[0]["id"], "score": 0.8, "excerpt": "Kennzeichnung vor Teilezuordnung prüfen."}]
        return (AnalysisResult("Störung", "normal", "", CUSTOMER_TEXT, "LiteLLM + lokales RAG", "", False,
                               "Kennzeichnung eines Spannmoduls ist unleserlich.", INTERNAL_TEXT,
                               "Support-Ticket", True, "Die Kennzeichnung wird zur Zuordnung benötigt."),
                context, "nicht erforderlich", "Keine Bestandsprüfung erforderlich")

    def unexpected_smtp(*args, **kwargs):
        pytest.fail("Adding or validating customer information must not send an email")

    monkeypatch.setattr("app.main.analyze", analyze)
    monkeypatch.setattr("app.main.smtplib.SMTP", unexpected_smtp)
    settings = Settings(tmp_path, tmp_path / "service.db", 1024 * 1024, "alice@example.org",
                        "http://unused", "", "chat-model", smtp_host="smtp.example.org", smtp_starttls=False)
    with TestClient(create_app(settings)) as test_client:
        test_client.app.state.analysis_calls = analysis_calls
        assert test_client.post("/knowledge", files={"file": (
            "spannmodul.txt", b"Spannmodul: Kennzeichnung vor Teilezuordnung pruefen.", "text/plain",
        )}, follow_redirects=False).status_code == 303
        yield test_client


def create_pending_inquiry(client):
    created = client.post("/requests", data={
        "customer_name": "Demo Gehäusetechnik", "customer_email": "kunde@example.org",
        "subject": "Kennzeichnung Spannmodul", "request_text": REQUEST_TEXT, "intent": "analyze",
    }, follow_redirects=False)
    assert created.status_code == 303
    url = created.headers["location"].split("#")[0]
    prepared = client.post(url + "/review", data={
        "category": "Störung", "priority": "normal", "response_text": CUSTOMER_TEXT,
        "internal_note": INTERNAL_TEXT, "action_type": "Support-Ticket", "intent": "inquire",
    }, follow_redirects=False)
    assert prepared.status_code == 303
    return url


def snapshot(client):
    with client.app.state.database.connect() as connection:
        return {table: [dict(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY id")]
                for table in ("service_requests", "service_actions", "rag_matches", "audit_events")}


@pytest.mark.parametrize("reply", ("ja", "nein", " nein ", "0"))
def test_short_customer_answers_are_accepted_and_clear_stale_analysis_without_sending_or_reanalyzing(client, reply):
    url = create_pending_inquiry(client)
    before = snapshot(client)
    analysis_count = len(client.app.state.analysis_calls)
    response = client.post(url + "/customer-reply", data={"customer_reply": reply}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == url + "#request"
    after = snapshot(client)
    item = after["service_requests"][0]
    assert item["request_text"].startswith(REQUEST_TEXT + "\n\nKundenrückfrage vom")
    assert CUSTOMER_TEXT in item["request_text"]
    assert item["request_text"].index(CUSTOMER_TEXT) < item["request_text"].index("Ergänzende Kundenangaben")
    assert item["request_text"].endswith("\n" + reply.strip())
    assert item["status"] == "Erfasst"
    assert item["resolved_at"] is None
    assert item["resolution_sent_at"] is None
    assert item["direct_solution"] == 0
    for field in ("category", "priority", "spare_part_ref", "inventory_status", "inventory_detail", "response_text", "analysis_mode", "analysis_warning", "inquiry_needed"):
        assert item[field] is None
    for field in ("analysis_summary", "internal_note", "recommended_action", "selected_action", "inquiry_reason"):
        assert item[field] == ""
    assert after["rag_matches"] == []
    assert len(after["service_actions"]) == len(before["service_actions"]) == 1
    assert after["service_actions"][0]["status"] == "Ersetzt"
    assert after["service_actions"][0]["payload"] == before["service_actions"][0]["payload"]
    assert len(client.app.state.analysis_calls) == analysis_count


LONG_REPLY = '<script>alert("draft")</script>' + "x" * 20001


@pytest.mark.parametrize("data,value", (
    ({"customer_reply": ""}, ""),
    ({"customer_reply": " \t\n "}, " \t\n "),
    ({}, ""),
    ({"customer_reply": LONG_REPLY}, LONG_REPLY),
))
def test_invalid_customer_reply_renders_inline_html_preserves_input_and_leaves_all_saved_data_unchanged(client, data, value):
    url = create_pending_inquiry(client)
    before = snapshot(client)
    response = client.post(url + "/customer-reply", data=data, follow_redirects=False)
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("text/html")
    assert response.context["customer_reply_error"]
    assert response.context["customer_reply_value"] == value
    assert f'action="{url}/customer-reply"' in response.text
    assert 'name="customer_reply"' in response.text
    assert CUSTOMER_TEXT in response.text
    assert snapshot(client) == before
    if value:
        # Rendered form input is sticky while user-supplied markup stays inert.
        textarea = response.text.split('name="customer_reply"', 1)[1].split(">", 1)[1].split("</textarea>", 1)[0]
        assert unescape(textarea) == value
        assert '<script>alert("draft")</script>' not in response.text


def test_stale_closed_or_currently_sending_inquiry_returns_html_feedback_without_mutating_saved_data(client):
    for conflict in ("closed", "sending"):
        url = create_pending_inquiry(client)
        request_id = int(url.rsplit("/", 1)[-1])
        if conflict == "closed":
            completed = client.post(url + "/review", data={
                "category": "Störung", "priority": "normal", "response_text": "Die Kennzeichnung wurde bereits geklärt.",
                "internal_note": INTERNAL_TEXT, "intent": "complete",
            }, follow_redirects=False)
            assert completed.status_code == 303
        else:
            with client.app.state.database.connect() as connection:
                connection.execute("UPDATE service_actions SET status='Wird versendet' WHERE service_request_id=?", (request_id,))
        before = snapshot(client)
        response = client.post(url + "/customer-reply", data={"customer_reply": "nein"}, follow_redirects=False)
        assert response.status_code == 409
        assert response.headers["content-type"].startswith("text/html")
        assert response.context["customer_reply_error"]
        assert response.context["customer_reply_value"] == "nein"
        assert response.context["customer_reply_error"] in response.text
        assert snapshot(client) == before


def test_customer_reply_validation_keeps_another_owners_request_private(client):
    url = create_pending_inquiry(client)
    before = snapshot(client)
    for data in ({"customer_reply": "nein"}, {}, {"customer_reply": LONG_REPLY}):
        response = client.post(url + "/customer-reply", data=data,
                               headers={"X-User": "other@example.org"}, follow_redirects=False)
        assert response.status_code == 404
        assert "Kennzeichnung Spannmodul" not in response.text
        assert CUSTOMER_TEXT not in response.text
    assert snapshot(client) == before
