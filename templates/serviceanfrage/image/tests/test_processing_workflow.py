from dataclasses import replace
import json

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.intelligence import AnalysisResult
from app.main import create_app


ORIGINAL = "Ein Spannmodul arbeitet bei 6 bar unzuverlässig."
CLOSING = "Guten Tag, Ihr Anliegen wird von unserem Technikteam geprüft."
QUESTION = "Guten Tag, bitte senden Sie ein lesbares Foto der Modulkennzeichnung."
INTERNAL = "Anliegen: Spannfehler. Bekannt: 6 bar. Offen: Kennzeichnung. Nächster Schritt: Foto prüfen."
RESULT = AnalysisResult("Störung", "normal", "", CLOSING, "LiteLLM + lokales RAG", "", False,
                        summary="Ein Spannmodul arbeitet unzuverlässig.", internal_note=INTERNAL,
                        recommended_action="Support-Ticket", inquiry_needed=True,
                        inquiry_reason="Die Kennzeichnung wird zur Teilezuordnung benötigt.", inquiry_text=QUESTION)


@pytest.fixture
def client(tmp_path, monkeypatch):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024 * 1024, "alice", "http://unused", "", "chat-model")
    calls = []

    def analyze(_settings, _customer, _subject, text, _documents, _inventory):
        with app.state.database.connect() as connection:
            before = dict(connection.execute("SELECT * FROM service_requests ORDER BY id DESC").fetchone())
        calls.append({"text": text, "before": before})
        return replace(RESULT), [], "nicht erforderlich", "Keine Bestandsprüfung erforderlich"

    def unexpected_send(*args, **kwargs):
        pytest.fail("Choosing or preparing the next step must not send an email")

    monkeypatch.setattr("app.main.analyze", analyze)
    monkeypatch.setattr("app.main.smtplib.SMTP", unexpected_send)
    app = create_app(settings)
    app.state.analysis_calls = calls
    with TestClient(app) as test_client:
        yield test_client


def new_request(client, *, analyze=True):
    created = client.post("/requests", data={"customer_name": "Demo Gehäusetechnik",
                          "customer_email": "kunde@example.org", "subject": "Spannmodul",
                          "request_text": ORIGINAL}, follow_redirects=False)
    assert created.status_code == 303
    url = created.headers["location"]
    if analyze:
        assert client.post(url + "/analyze", follow_redirects=False).status_code == 303
    return url


def saved(client, url):
    request_id = int(url.rsplit("/", 1)[-1])
    with client.app.state.database.connect() as connection:
        item = dict(connection.execute("SELECT * FROM service_requests WHERE id=?", (request_id,)).fetchone())
        actions = [dict(row) for row in connection.execute("SELECT * FROM service_actions WHERE service_request_id=? ORDER BY id", (request_id,))]
    return item, actions


def choice(method="delegate", **changes):
    return {"category": "Störung", "priority": "normal", "processing_method": method,
            "action_type": "Support-Ticket", **changes}


def choose(client, url, method="delegate", **changes):
    response = client.post(url + "/processing", data=choice(method, **changes), follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == url + "#resolution"


def prepare_question(client, url):
    choose(client, url, "inquire")
    response = client.post(url + "/review", data={**choice("inquire"), "intent": "inquire", "response_text": QUESTION}, follow_redirects=False)
    assert response.status_code == 303
    return saved(client, url)


@pytest.mark.parametrize("method", ("delegate", "inquire", "complete"))
def test_selecting_processing_does_not_execute_action_or_reanalyze_and_keeps_all_drafts(client, method):
    url = new_request(client)
    before, _ = saved(client, url)
    choose(client, url, method, category="Anfrage", priority="hoch", action_type="Support-Ticket")
    item, actions = saved(client, url)
    assert (item["processing_method"], item["selected_action"], item["category"], item["priority"]) == (method, "Support-Ticket", "Anfrage", "hoch")
    for field in ("response_text", "inquiry_text", "internal_note", "request_text", "analysis_summary", "recommended_action", "inquiry_needed", "direct_solution", "status"):
        assert item[field] == before[field]
    assert not actions
    assert len(client.app.state.analysis_calls) == 1
    reloaded = client.get(url)
    assert reloaded.context["processing_method"] == method
    assert reloaded.context["selected_forwarding_type"] == "Support-Ticket"
    assert reloaded.context["recommended_method"] == "inquire"


@pytest.mark.parametrize("changes", ({"processing_method": "unknown"}, {"category": "unknown"}, {"priority": "unknown"}, {"action_type": "E-Mail-Antwort"}))
def test_invalid_processing_selection_does_not_change_state_or_create_action(client, changes):
    url = new_request(client)
    before = saved(client, url)
    assert client.post(url + "/processing", data=choice(**changes)).status_code == 422
    assert saved(client, url) == before
    assert len(client.app.state.analysis_calls) == 1


@pytest.mark.parametrize("missing", ("category", "priority", "processing_method", "action_type"))
def test_processing_selection_requires_all_selection_fields(client, missing):
    url = new_request(client)
    data = choice()
    data.pop(missing)
    before = saved(client, url)
    assert client.post(url + "/processing", data=data).status_code == 422
    assert saved(client, url) == before


def test_processing_selection_is_owner_scoped_and_blocked_before_analysis_or_after_completion(client):
    url = new_request(client, analyze=False)
    before = saved(client, url)
    assert client.post(url + "/processing", data=choice()).status_code == 409
    assert saved(client, url) == before
    assert not client.app.state.analysis_calls
    assert client.post(url + "/analyze", follow_redirects=False).status_code == 303
    before = saved(client, url)
    assert client.post(url + "/processing", data=choice(), headers={"X-User": "bob"}).status_code == 404
    assert saved(client, url) == before
    choose(client, url, "complete")
    assert client.post(url + "/review", data={**choice("complete"), "intent": "complete", "response_text": CLOSING}, follow_redirects=False).status_code == 303
    before = saved(client, url)
    assert before[0]["status"] == "Gelöst"
    assert client.post(url + "/processing", data=choice()).status_code == 409
    assert saved(client, url) == before
    assert len(client.app.state.analysis_calls) == 1


def test_internal_handoff_requires_no_customer_answer_and_retains_manual_override(client):
    url = new_request(client)
    choose(client, url, "delegate", action_type="Wartungsauftrag")
    note = "Intern: Inspektion der Spannvorrichtung abstimmen; noch kein Termin vereinbart."
    draft = {**choice("delegate", action_type="Wartungsauftrag"), "intent": "save", "internal_note": note}
    assert client.post(url + "/review", data=draft, follow_redirects=False).status_code == 303
    item, actions = saved(client, url)
    assert not actions
    assert item["response_text"] == CLOSING
    assert item["inquiry_text"] == QUESTION
    assert item["recommended_action"] == "Support-Ticket"
    assert item["processing_method"] == "delegate"
    assert client.post(url + "/review", data={**draft, "intent": "delegate"}, follow_redirects=False).status_code == 303
    item, actions = saved(client, url)
    assert item["status"] == "Aktion erstellt"
    assert item["response_text"] == CLOSING
    assert item["inquiry_text"] == QUESTION
    assert len(actions) == 1
    assert actions[0]["action_type"] == "Wartungsauftrag"
    payload = json.loads(actions[0]["payload"])
    assert payload["body"] == note
    assert payload["internal_note"] == note
    assert payload["customer_response"] == CLOSING
    assert len(client.app.state.analysis_calls) == 1


def test_internal_handoff_cannot_be_created_without_meaningful_internal_text(client):
    url = new_request(client)
    choose(client, url)
    before = saved(client, url)
    assert client.post(url + "/review", data={**choice(), "intent": "delegate", "internal_note": " "}).status_code == 422
    assert saved(client, url) == before


def test_question_draft_and_edits_preserve_the_separate_closing_answer(client):
    url = new_request(client)
    choose(client, url, "inquire")
    edited = "Guten Tag, bitte senden Sie ein Foto und nennen Sie die Modulkennzeichnung."
    form = {**choice("inquire"), "response_text": edited, "intent": "save"}
    assert client.post(url + "/review", data=form, follow_redirects=False).status_code == 303
    item, actions = saved(client, url)
    assert not actions
    assert item["response_text"] == CLOSING
    assert item["inquiry_text"] == edited
    assert client.post(url + "/review", data={**form, "intent": "inquire"}, follow_redirects=False).status_code == 303
    item, actions = saved(client, url)
    assert item["status"] == "Rückfrage offen"
    assert item["response_text"] == CLOSING
    assert item["inquiry_text"] == edited
    assert item["resolved_at"] is None
    assert len(actions) == 1
    payload = json.loads(actions[0]["payload"])
    assert payload["inquiry"] is True
    assert payload["body"] == edited
    assert CLOSING not in payload["body"]
    assert INTERNAL not in payload["body"]
    assert len(client.app.state.analysis_calls) == 1


def test_completing_from_an_open_question_uses_the_closing_answer_only(client):
    url = new_request(client)
    prepare_question(client, url)
    choose(client, url, "complete")
    final_answer = "Guten Tag, vielen Dank für Ihre Rückmeldung. Der Fall kann abgeschlossen werden."
    assert client.post(url + "/review", data={**choice("complete"), "intent": "complete", "response_text": final_answer}, follow_redirects=False).status_code == 303
    item, actions = saved(client, url)
    assert item["status"] == "Gelöst"
    assert item["response_text"] == final_answer
    assert item["inquiry_text"] == QUESTION
    assert len(actions) == 2
    payload = json.loads(actions[-1]["payload"])
    assert payload["resolution"] is True
    assert not payload.get("inquiry")
    assert payload["body"] == final_answer
    assert item["resolved_at"]
    assert item["resolution_sent_at"] is None
    assert len(client.app.state.analysis_calls) == 1


def test_customer_text_is_required_for_question_and_completion_but_not_internal_handoff(client):
    url = new_request(client)
    for method in ("inquire", "complete"):
        choose(client, url, method)
        before = saved(client, url)
        assert client.post(url + "/review", data={**choice(method), "intent": method}).status_code == 422
        assert saved(client, url) == before


def test_stale_processing_form_and_mismatched_action_intent_do_not_mutate_state(client):
    url = new_request(client)
    choose(client, url, "inquire")
    before = saved(client, url)
    stale = {**choice("delegate"), "intent": "delegate", "internal_note": INTERNAL}
    assert client.post(url + "/review", data=stale).status_code == 409
    assert saved(client, url) == before
    mismatch = {**choice("inquire"), "intent": "complete", "response_text": CLOSING}
    assert client.post(url + "/review", data=mismatch).status_code == 422
    assert saved(client, url) == before
    assert len(client.app.state.analysis_calls) == 1


@pytest.mark.parametrize("intent", ("resolve", "follow_up"))
def test_new_processing_forms_reject_legacy_intents_without_mutating_the_saved_choice(client, intent):
    url = new_request(client)
    choose(client, url, "inquire")
    before = saved(client, url)
    response = client.post(url + "/review", data={**choice("inquire"), "intent": intent,
                                                  "response_text": QUESTION, "internal_note": INTERNAL})
    assert response.status_code == 422
    assert saved(client, url) == before
    assert len(client.app.state.analysis_calls) == 1


@pytest.mark.parametrize("current_selection", ({"action_type": "Vertriebsanfrage"}, {"category": "Anfrage"}, {"priority": "hoch"}))
def test_other_tab_selection_changes_reject_stale_action_form_even_with_same_processing_method(client, current_selection):
    url = new_request(client)
    # Tab A selected material forwarding and retained its action form.
    choose(client, url, "delegate", action_type="Materialbestellung")
    old_form = {**choice("delegate", action_type="Materialbestellung"), "intent": "delegate", "internal_note": INTERNAL}
    # Tab B changed the recipient type or classification without changing method.
    choose(client, url, "delegate", **{"action_type": "Materialbestellung", **current_selection})
    before = saved(client, url)
    assert client.post(url + "/review", data=old_form).status_code == 409
    assert saved(client, url) == before
    # Each distinct explicit material/sales selection prepares its own CSV.
    assert len(before[1]) == 2
    assert before[1][0]["action_type"] == "Materialbestellung"
    assert before[1][-1]["action_type"] == current_selection.get("action_type", "Materialbestellung")
    assert all(action["status"] == "Entwurf" for action in before[1])
    assert len(client.app.state.analysis_calls) == 1


def test_explicit_reanalysis_replaces_the_manual_choice_with_the_new_recommendation_without_executing_it(client):
    url = new_request(client)
    choose(client, url, "delegate", action_type="Support-Ticket")
    assert client.post(url + "/analyze", data={"replace": "true"}, follow_redirects=False).status_code == 303
    item, actions = saved(client, url)
    assert item["processing_method"] == "inquire"
    assert item["selected_action"] == "Support-Ticket"
    assert item["inquiry_text"] == QUESTION
    assert not actions
    assert len(client.app.state.analysis_calls) == 2
    page = client.get(url)
    assert page.context["processing_method"] == "inquire"
    assert page.context["selected_forwarding_type"] == "Support-Ticket"


def test_customer_reply_can_automatically_reanalyze_including_question_context(client):
    url = new_request(client)
    _, old_actions = prepare_question(client, url)
    reply = "Die Kennzeichnung lautet SP-001. Ein Foto liegt uns derzeit nicht vor."
    response = client.post(url + "/customer-reply", data={"customer_reply": reply, "intent": "analyze"}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == url + "#resolution"
    calls = client.app.state.analysis_calls
    assert len(calls) == 2
    assert ORIGINAL in calls[-1]["text"]
    assert QUESTION in calls[-1]["text"]
    assert reply in calls[-1]["text"]
    assert calls[-1]["before"]["status"] == "Erfasst"
    for field in ("processing_method", "selected_action", "inquiry_text", "internal_note", "analysis_summary"):
        assert calls[-1]["before"][field] == ""
    item, actions = saved(client, url)
    assert item["status"] == "Antwortentwurf"
    assert item["processing_method"] == "inquire"
    assert item["selected_action"] == "Support-Ticket"
    assert item["inquiry_text"] == QUESTION
    assert item["response_text"] == CLOSING
    assert len(actions) == len(old_actions)
    assert actions[0]["status"] == "Ersetzt"
    assert actions[0]["payload"] == old_actions[0]["payload"]


def test_answered_sent_question_stays_history_and_is_not_reused_as_a_new_question(client, monkeypatch):
    url = new_request(client)
    _, original_actions = prepare_question(client, url)
    old_action = original_actions[0]
    # Represent an already sent historical email without exercising SMTP.
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_actions SET status='Versendet' WHERE id=?", (old_action["id"],))

    def analyze_complete_request(_settings, _customer, _subject, text, _documents, _inventory):
        client.app.state.analysis_calls.append({"text": text})
        return (replace(RESULT, inquiry_needed=False, inquiry_reason="Die Angaben reichen zur internen Prüfung aus.",
                        inquiry_text=""), [], "nicht erforderlich", "Keine Bestandsprüfung erforderlich")

    monkeypatch.setattr("app.main.analyze", analyze_complete_request)
    reply = "Die Kennzeichnung lautet SP-001. Weitere Angaben liegen nicht vor."
    assert client.post(url + "/customer-reply", data={"customer_reply": reply, "intent": "analyze"}, follow_redirects=False).status_code == 303
    item, actions = saved(client, url)
    assert item["status"] == "Antwortentwurf"
    assert item["inquiry_needed"] == 0
    assert item["inquiry_text"] == ""
    assert len(actions) == 1
    assert actions[0]["status"] == "Versendet"
    assert actions[0]["payload"] == old_action["payload"]
    assert QUESTION in client.app.state.analysis_calls[-1]["text"]
    assert reply in client.app.state.analysis_calls[-1]["text"]

    # A human may choose a new question despite the model's recommendation;
    # the prior, answered question must not return as the new editable draft.
    choose(client, url, "inquire")
    page = client.get(url)
    assert page.context["processing_method"] == "inquire"
    assert page.context["recommended_method"] == "delegate"
    assert page.context["inquiry_text"] == ""
    assert 'minlength="5" required></textarea>' in page.text
    history = page.context["actions"][0]
    assert history["status"] == "Versendet"
    assert history["data"]["body"] == QUESTION
    assert len(client.app.state.analysis_calls) == 2


def test_default_customer_reply_keeps_legacy_save_without_automatic_analysis(client):
    url = new_request(client)
    prepare_question(client, url)
    assert client.post(url + "/customer-reply", data={"customer_reply": "nein"}, follow_redirects=False).status_code == 303
    item, actions = saved(client, url)
    assert item["status"] == "Erfasst"
    assert item["response_text"] is None
    assert item["inquiry_needed"] is None
    for field in ("processing_method", "selected_action", "inquiry_text", "internal_note", "analysis_summary", "recommended_action"):
        assert item[field] == ""
    assert ORIGINAL in item["request_text"]
    assert QUESTION in item["request_text"]
    assert "nein" in item["request_text"]
    assert len(client.app.state.analysis_calls) == 1
    assert len(actions) == 1
    assert actions[0]["status"] == "Ersetzt"


@pytest.mark.parametrize("reply", ("", " \n ", "a" * 20001))
def test_invalid_customer_reply_does_not_start_analysis_or_clear_drafts(client, reply):
    url = new_request(client)
    prepare_question(client, url)
    before = saved(client, url)
    response = client.post(url + "/customer-reply", data={"customer_reply": reply, "intent": "analyze"})
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("text/html")
    assert saved(client, url) == before
    assert len(client.app.state.analysis_calls) == 1


def test_customer_reply_autoanalysis_remains_owner_scoped_and_requires_open_question(client):
    url = new_request(client)
    before = saved(client, url)
    reply = {"customer_reply": "SP-001", "intent": "analyze"}
    assert client.post(url + "/customer-reply", data=reply).status_code == 409
    assert saved(client, url) == before
    prepare_question(client, url)
    before = saved(client, url)
    assert client.post(url + "/customer-reply", data=reply, headers={"X-User": "bob"}).status_code == 404
    assert saved(client, url) == before
    assert len(client.app.state.analysis_calls) == 1
