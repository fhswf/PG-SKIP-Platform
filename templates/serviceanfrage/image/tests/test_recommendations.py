from dataclasses import replace
import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.intelligence import AnalysisResult
from app.main import create_app


CUSTOMER_RESPONSE = "Guten Tag, bitte senden Sie uns ein Foto der Kennzeichnung des Spannmoduls."
INTERNAL_NOTE = "Spannfehler bei 6 bar. Kennzeichnung offen. Nächster Schritt: Kundenfoto fachlich prüfen."
INQUIRY_REASON = "Die Kennzeichnung fehlt für die eindeutige Zuordnung des betroffenen Spannmoduls."


@pytest.fixture
def client(tmp_path, monkeypatch):
    result = AnalysisResult("Störung", "normal", "", CUSTOMER_RESPONSE, "LiteLLM + lokales RAG", "", False,
                            "Ein Spannmodul spannt unregelmäßig.", INTERNAL_NOTE,
                            "Materialbestellung", True, INQUIRY_REASON)

    def analyze(*args):
        return result, [], "nicht erforderlich", "Keine Ersatzteilbestandsprüfung erforderlich"

    monkeypatch.setattr("app.main.analyze", analyze)
    settings = Settings(tmp_path, tmp_path / "service.db", 1024 * 1024, "alice@example.org", "http://unused", "", "chat-model")
    with TestClient(create_app(settings)) as test_client:
        test_client.app.state.analysis_result = result
        yield test_client


def create_analyzed_request(client):
    response = client.post("/requests", data={
        "customer_name": "Demo Gehäusetechnik", "customer_email": "kunde@example.org", "subject": "Spannmodul prüfen",
        "request_text": "Ein Spannmodul spannt bei 6 bar unregelmäßig. Die Kennzeichnung ist unleserlich.",
        "intent": "analyze",
    }, follow_redirects=False)
    assert response.status_code == 303
    return response.headers["location"].split("#")[0]


def request_row(client, url):
    with client.app.state.database.connect() as connection:
        return dict(connection.execute("SELECT * FROM service_requests WHERE id=?", (int(url.rsplit("/", 1)[-1]),)).fetchone())


def review_data(**changes):
    return {"category": "Störung", "priority": "normal", "response_text": CUSTOMER_RESPONSE,
            "internal_note": INTERNAL_NOTE, "intent": "save", **changes}


def test_model_recommendations_are_saved_preselected_and_do_not_create_or_send_an_action(client):
    url = create_analyzed_request(client)
    item = request_row(client, url)
    assert item["recommended_action"] == "Materialbestellung"
    assert item["selected_action"] == "Materialbestellung"
    assert item["processing_method"] == "inquire"
    assert item["inquiry_needed"] == 1
    assert item["inquiry_reason"] == INQUIRY_REASON
    assert item["status"] == "Antwortentwurf"
    assert item["resolution_sent_at"] is None
    page = client.get(url)
    assert page.status_code == 200
    # The model recommendation takes precedence over the category's Support-Ticket default.
    assert page.context["selected_forwarding_type"] == "Materialbestellung"
    assert INQUIRY_REASON not in page.text
    with client.app.state.database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM service_actions").fetchone()[0] == 0
    assert client.get(url, headers={"X-User": "other@example.org"}).status_code == 404


def test_saved_user_choice_survives_category_change_and_preserves_original_model_recommendation(client):
    url = create_analyzed_request(client)
    assert client.post(url + "/review", data=review_data(action_type="Vertriebsanfrage"), follow_redirects=False).status_code == 303
    assert client.post(url + "/review", data=review_data(category="Wartung"), follow_redirects=False).status_code == 303
    item = request_row(client, url)
    assert item["category"] == "Wartung"
    assert item["selected_action"] == "Vertriebsanfrage"
    assert item["recommended_action"] == "Materialbestellung"
    assert item["inquiry_needed"] == 1
    assert item["inquiry_reason"] == INQUIRY_REASON
    assert client.get(url).context["selected_forwarding_type"] == "Vertriebsanfrage"
    # A caller omitting action_type must still use the explicitly saved selection.
    assert client.post(url + "/review", data=review_data(category="Wartung", intent="delegate"), follow_redirects=False).status_code == 303
    with client.app.state.database.connect() as connection:
        action = connection.execute("SELECT * FROM service_actions").fetchone()
    assert action["action_type"] == "Vertriebsanfrage"
    assert json.loads(action["payload"])["body"] == INTERNAL_NOTE


@pytest.mark.parametrize("recommended_action,expected_action", (("Materialbestellung", "Materialbestellung"), ("", "Support-Ticket")))
def test_missing_user_choice_uses_model_recommendation_then_category_default(client, recommended_action, expected_action):
    client.app.state.analysis_result.recommended_action = recommended_action
    url = create_analyzed_request(client)
    assert client.get(url).context["selected_forwarding_type"] == expected_action
    assert client.post(url + "/review", data=review_data(intent="delegate"), follow_redirects=False).status_code == 303
    with client.app.state.database.connect() as connection:
        action = connection.execute("SELECT * FROM service_actions").fetchone()
    assert action["action_type"] == expected_action


def test_explicit_reanalysis_clears_user_override_and_uses_new_model_advice(client, monkeypatch):
    url = create_analyzed_request(client)
    assert client.post(url + "/review", data=review_data(action_type="Vertriebsanfrage"), follow_redirects=False).status_code == 303
    old = request_row(client, url)
    updated = replace(client.app.state.analysis_result, recommended_action="Wartungsauftrag", inquiry_needed=False,
                      inquiry_reason="Alle Angaben liegen für die interne Terminplanung vor.")
    monkeypatch.setattr("app.main.analyze", lambda *args: (updated, [], "nicht erforderlich", "Keine Bestandsprüfung erforderlich"))
    assert client.post(url + "/analyze").status_code == 409
    assert request_row(client, url) == old
    assert client.post(url + "/analyze", data={"replace": "true"}, follow_redirects=False).status_code == 303
    item = request_row(client, url)
    assert item["selected_action"] == "Wartungsauftrag"
    assert item["processing_method"] == "delegate"
    assert item["recommended_action"] == "Wartungsauftrag"
    assert item["inquiry_needed"] == 0
    assert item["inquiry_reason"] == updated.inquiry_reason
    assert client.get(url).context["selected_forwarding_type"] == "Wartungsauftrag"


@pytest.mark.parametrize("inquiry_needed,reason", (
    (True, INQUIRY_REASON),
    (False, "Die Anfrage enthält alle für die interne Bearbeitung benötigten Angaben."),
    (None, ""),
))
def test_inquiry_recommendation_is_independent_of_whether_customer_request_is_directly_resolvable(client, inquiry_needed, reason):
    result = client.app.state.analysis_result
    result.direct_solution = False
    result.inquiry_needed = inquiry_needed
    result.inquiry_reason = reason
    url = create_analyzed_request(client)
    item = request_row(client, url)
    assert item["direct_solution"] == 0
    assert item["inquiry_needed"] == (None if inquiry_needed is None else int(inquiry_needed))
    assert item["inquiry_reason"] == reason
    page = client.get(url)
    assert page.status_code == 200
    assert page.context["item"]["inquiry_needed"] == item["inquiry_needed"]
    recommendation = page.text.split('class="processing-options"', 1)[1].split("</fieldset>", 1)[0]
    expected_method = "inquire" if inquiry_needed else "delegate"
    assert page.context["recommended_method"] == expected_method
    option = recommendation.split(f'value="{expected_method}"', 1)[1].split("</label>", 1)[0]
    assert "checked" in option
    if inquiry_needed is None:
        assert "Rückfrage erforderlich" not in recommendation
        assert "LLM-Empfehlung" not in recommendation
    else:
        assert "LLM-Empfehlung" in recommendation
    if reason:
        assert reason not in recommendation


def test_new_customer_information_clears_outdated_recommendations_until_next_analysis(client):
    url = create_analyzed_request(client)
    assert client.post(url + "/review", data=review_data(intent="inquire", action_type="Wartungsauftrag"), follow_redirects=False).status_code == 303
    reply = client.post(url + "/customer-reply", data={"customer_reply": "Die Kennzeichnung lautet SP-001. Ein Foto liegt jetzt vor."}, follow_redirects=False)
    assert reply.status_code == 303
    item = request_row(client, url)
    assert item["status"] == "Erfasst"
    assert item["recommended_action"] == ""
    assert item["selected_action"] == ""
    assert item["inquiry_needed"] is None
    assert item["inquiry_reason"] == ""
    assert item["analysis_mode"] is None
    assert item["resolution_sent_at"] is None
    with client.app.state.database.connect() as connection:
        assert connection.execute("SELECT status FROM service_actions").fetchone()[0] == "Ersetzt"
