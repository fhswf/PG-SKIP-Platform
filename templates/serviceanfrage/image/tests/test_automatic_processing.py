"""Analysis selects the next step; people review execution before external actions."""

import csv
from dataclasses import replace
import io
import json

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.intelligence import AnalysisResult
from app.main import create_app


TEXT = "Ein Spannmodul arbeitet bei 6 bar unzuverlässig. Wir benötigen außerdem zwei Sets PN-001."
ANSWER = "Guten Tag, die weitere fachliche Prüfung kann mit Ihren Angaben vorbereitet werden."
QUESTION = "Guten Tag, bitte nennen Sie die genaue Anlagenbezeichnung für die Zuordnung."
NOTE = "Anliegen: Spannmodul prüfen. Bekannt: 6 bar. Nächster Schritt: interne Diagnose."
RESULT = AnalysisResult("Störung", "normal", "PN-001", ANSWER, "LiteLLM + lokales RAG", "", False,
                        summary="Spannmodul unzuverlässig und zwei Sets angefragt.", internal_note=NOTE,
                        recommended_action="Support-Ticket", inquiry_needed=False, inquiry_text=QUESTION,
                        material_items=[{"sku": "PN-001", "quantity": 2, "unit": "SATZ", "evidence": "zwei Sets PN-001"}])


@pytest.fixture
def client(tmp_path, monkeypatch):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024 * 1024, "alice", "http://unused", "", "chat-model")
    app = create_app(settings)
    app.state.analysis_result = RESULT
    app.state.analysis_calls = []
    app.state.during_analysis = None

    def analyze(_settings, _customer, _subject, text, _documents, _inventory):
        app.state.analysis_calls.append(text)
        if app.state.during_analysis:
            app.state.during_analysis()
        return replace(app.state.analysis_result), [], "nicht verfügbar", "PN-001: Bestand 0 SATZ"

    def unexpected_send(*args, **kwargs):
        pytest.fail("Automatic selection must never send mail or create a remote order")

    monkeypatch.setattr("app.main.analyze", analyze)
    monkeypatch.setattr("app.main.smtplib.SMTP", unexpected_send)
    with TestClient(app) as instance:
        with app.state.database.connect() as connection:
            connection.execute(
                "INSERT INTO inventory_items(owner,sku,description,stock,unit,source_name,updated_at,purchase_price,purchase_unit,sales_price,sales_unit,currency) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                ("alice", "PN-001", "Pneumatikset", 0, "SATZ", "stock.xlsx", "2026-10-21T10:00:00+00:00", "90", "SATZ", "108", "SATZ", "EUR"),
            )
        yield instance


def create_case(client, *, analyze=False):
    response = client.post("/requests", data={"customer_name": "Demo Kunde", "customer_email": "kunde@example.org",
                           "subject": "Spannmodul und Sets", "request_text": TEXT, "intent": "analyze" if analyze else "save"}, follow_redirects=False)
    assert response.status_code == 303
    return response.headers["location"].split("#", 1)[0], response


def saved(client):
    with client.app.state.database.connect() as connection:
        return {table: [dict(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY id")]
                for table in ("service_requests", "service_actions", "audit_events", "inventory_items")}


def analyze_case(client, url, **changes):
    client.app.state.analysis_result = replace(RESULT, **changes)
    response = client.post(url + "/analyze", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == url + "#resolution"
    return saved(client)


def choice(method="delegate", action="Support-Ticket", **changes):
    return {"category": "Störung", "priority": "normal", "processing_method": method, "action_type": action, **changes}


@pytest.mark.parametrize("inquiry_needed,direct_solution,method", [
    (True, True, "inquire"), (True, False, "inquire"),
    (False, True, "complete"), (None, True, "complete"),
    (False, False, "delegate"), (None, False, "delegate"),
])
def test_analysis_automatically_persists_the_recommended_method_with_question_priority(client, inquiry_needed, direct_solution, method):
    url, _ = create_case(client)
    current = analyze_case(client, url, inquiry_needed=inquiry_needed, direct_solution=direct_solution)
    item = current["service_requests"][0]
    assert (item["processing_method"], item["selected_action"], item["status"]) == (method, "Support-Ticket", "Antwortentwurf")
    assert item["response_text"] == ANSWER and item["internal_note"] == NOTE
    assert item["resolved_at"] is None and item["resolution_sent_at"] is None
    assert not current["service_actions"]
    assert len(client.app.state.analysis_calls) == 1


@pytest.mark.parametrize("action,expected_status,action_count", [
    ("Support-Ticket", "Antwortentwurf", 0), ("Wartungsauftrag", "Antwortentwurf", 0),
    ("Materialbestellung", "Aktion erstellt", 1), ("Vertriebsanfrage", "Aktion erstellt", 1),
])
def test_analysis_prepares_only_material_or_sales_csv_and_leaves_text_handoffs_for_human_review(client, action, expected_status, action_count):
    url, _ = create_case(client)
    current = analyze_case(client, url, recommended_action=action)
    item = current["service_requests"][0]
    assert (item["processing_method"], item["selected_action"], item["status"]) == ("delegate", action, expected_status)
    assert len(current["service_actions"]) == action_count
    if action_count:
        prepared = current["service_actions"][0]
        assert prepared["action_type"] == action and prepared["status"] == "Entwurf"
        endpoint = "/material-csv-download" if action == "Materialbestellung" else "/sales-csv-download"
        response = client.get(url + endpoint)
        assert response.status_code == 200 and response.headers["content-type"].startswith("text/csv")
        exported = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";"))
        assert exported[0]["Menge"] == "2"
        assert saved(client) == current


@pytest.mark.parametrize("recommended", ["Materialbestellung", "Vertriebsanfrage"])
def test_an_automatic_customer_question_does_not_also_prepare_an_internal_csv(client, recommended):
    url, _ = create_case(client)
    current = analyze_case(client, url, recommended_action=recommended, inquiry_needed=True, direct_solution=True)
    item = current["service_requests"][0]
    assert (item["processing_method"], item["selected_action"], item["status"]) == ("inquire", recommended, "Antwortentwurf")
    assert not current["service_actions"]
    assert client.get(url + "/material-csv-download").status_code == 409
    assert client.get(url + "/sales-csv-download").status_code == 409
    assert saved(client) == current


def test_support_text_is_only_forwarded_after_the_person_reviews_and_confirms_it(client):
    url, _ = create_case(client)
    analyze_case(client, url)
    assert not saved(client)["service_actions"]
    reviewed = NOTE + " Ergänzung: Serviceteam prüft die passende Dokumentation."
    response = client.post(url + "/review", data={**choice(), "intent": "delegate", "internal_note": reviewed}, follow_redirects=False)
    assert response.status_code == 303
    current = saved(client)
    assert current["service_requests"][0]["status"] == "Aktion erstellt"
    assert len(current["service_actions"]) == 1
    assert json.loads(current["service_actions"][0]["payload"])["internal_note"] == reviewed


@pytest.mark.parametrize("method,changes,expected_status,payload_key", [
    ("inquire", {"inquiry_needed": True}, "Rückfrage offen", "inquiry"),
    ("complete", {"direct_solution": True}, "Gelöst", "resolution"),
])
def test_automatic_customer_method_still_requires_human_confirmation_and_never_sends(client, method, changes, expected_status, payload_key):
    url, _ = create_case(client)
    analyze_case(client, url, **changes)
    before = saved(client)
    assert before["service_requests"][0]["status"] == "Antwortentwurf"
    assert not before["service_actions"]
    text = QUESTION if method == "inquire" else ANSWER
    response = client.post(url + "/review", data={**choice(method), "intent": method, "response_text": text}, follow_redirects=False)
    assert response.status_code == 303
    current = saved(client)
    assert current["service_requests"][0]["status"] == expected_status
    assert len(current["service_actions"]) == 1
    action = current["service_actions"][0]
    assert action["status"] == "Versandbereit"
    assert json.loads(action["payload"])[payload_key] is True
    assert current["service_requests"][0]["resolution_sent_at"] is None


def test_create_and_analyze_intent_runs_the_same_automatic_selection_without_a_second_post(client):
    client.app.state.analysis_result = replace(RESULT, recommended_action="Vertriebsanfrage")
    url, response = create_case(client, analyze=True)
    assert response.headers["location"] == url + "#resolution"
    current = saved(client)
    assert current["service_requests"][0]["selected_action"] == "Vertriebsanfrage"
    assert len(current["service_actions"]) == 1
    assert len(client.app.state.analysis_calls) == 1


def test_local_fallback_is_selected_honestly_without_claiming_llm_analysis(client):
    url, _ = create_case(client)
    current = analyze_case(client, url, mode="Regelbasiert + lokales RAG", warning="LiteLLM-Verbindung fehlgeschlagen.",
                           recommended_action="Materialbestellung", inquiry_needed=None)
    item = current["service_requests"][0]
    assert item["analysis_mode"] == "Regelbasiert + lokales RAG"
    assert item["analysis_warning"] == "LiteLLM-Verbindung fehlgeschlagen."
    assert item["processing_method"] == "delegate" and item["selected_action"] == "Materialbestellung"
    assert len(current["service_actions"]) == 1


@pytest.mark.parametrize("recommendation", ["", "Unbekannte Aktion"])
def test_missing_or_invalid_action_recommendation_uses_the_category_default(client, recommendation):
    url, _ = create_case(client)
    current = analyze_case(client, url, recommended_action=recommendation, category="Wartung")
    item = current["service_requests"][0]
    assert item["processing_method"] == "delegate" and item["selected_action"] == "Wartungsauftrag"
    assert not current["service_actions"]


def test_reanalysis_replaces_an_old_manual_choice_with_the_new_recommendation(client):
    url, _ = create_case(client)
    analyze_case(client, url)
    assert client.post(url + "/processing", data=choice("complete"), follow_redirects=False).status_code == 303
    client.app.state.analysis_result = replace(RESULT, category="Wartung", priority="hoch", recommended_action="Wartungsauftrag", inquiry_needed=False)
    response = client.post(url + "/analyze", data={"replace": "true"}, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == url + "#resolution"
    current = saved(client)
    item = current["service_requests"][0]
    assert (item["category"], item["priority"], item["processing_method"], item["selected_action"]) == ("Wartung", "hoch", "delegate", "Wartungsauftrag")
    assert not current["service_actions"]
    assert len(client.app.state.analysis_calls) == 2


def test_corrected_maintenance_analysis_retires_the_wrong_material_draft_without_deleting_its_snapshot(client):
    created = client.post("/requests", data={"customer_name": "Demo Kunde", "customer_email": "kunde@example.org",
                          "subject": "Vorbeugende Wartung", "request_text": "Vorbeugende Wartung in Hagen. Bitte Pneumatikset PN-001 prüfen; Austausch nur nach vorheriger Abstimmung."}, follow_redirects=False)
    url = created.headers["location"]
    initial = analyze_case(client, url, category="Ersatzteil", recommended_action="Materialbestellung", inquiry_needed=False)
    wrong_action = initial["service_actions"][0]
    old_download = client.get(f'{url}/actions/{wrong_action["id"]}/csv-download').content
    summary = "Vorbeugende Wartung in Hagen gewünscht; Bauteile prüfen, Austausch erst nach Abstimmung."
    client.app.state.analysis_result = replace(RESULT, category="Wartung", recommended_action="Wartungsauftrag",
                                              summary=summary, inquiry_needed=False, material_items=[], spare_part_ref="")
    repaired = client.post(url + "/analyze", data={"replace": "true"}, follow_redirects=False)
    assert repaired.status_code == 303
    current = saved(client)
    item, old_action = current["service_requests"][0], current["service_actions"][0]
    assert (item["category"], item["selected_action"], item["status"]) == ("Wartung", "Wartungsauftrag", "Antwortentwurf")
    assert item["analysis_summary"] == summary and item["material_items"] == "[]"
    assert old_action["status"] == "Ersetzt" and old_action["payload"] == wrong_action["payload"]
    assert client.get(f'{url}/actions/{wrong_action["id"]}/csv-download').content == old_download
    assert client.get(url + "/material-csv-download").status_code == 409
    resolution = client.get(url).text.split('id="resolution"', 1)[1]
    assert "Wartungsauftrag vorbereiten" in resolution
    assert f'/actions/{wrong_action["id"]}/csv-download' not in resolution
    assert '<strong>Materialbestellung</strong>' not in client.get('/intern').text


def test_customer_reply_reanalysis_automatically_selects_its_new_result_and_preserves_question_history(client):
    url, _ = create_case(client)
    analyze_case(client, url, inquiry_needed=True)
    assert client.post(url + "/review", data={**choice("inquire"), "intent": "inquire", "response_text": QUESTION}, follow_redirects=False).status_code == 303
    old_action = saved(client)["service_actions"][0]
    client.app.state.analysis_result = replace(RESULT, recommended_action="Vertriebsanfrage", inquiry_needed=False)
    reply = "Die Anlage heißt BG-SPANN-001. Bitte das Angebot für die zwei Sets vorbereiten."
    response = client.post(url + "/customer-reply", data={"customer_reply": reply, "intent": "analyze"}, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == url + "#resolution"
    current = saved(client)
    item = current["service_requests"][0]
    assert (item["processing_method"], item["selected_action"], item["status"]) == ("delegate", "Vertriebsanfrage", "Aktion erstellt")
    assert len(current["service_actions"]) == 2
    assert current["service_actions"][0]["status"] == "Ersetzt"
    assert current["service_actions"][0]["payload"] == old_action["payload"]
    assert current["service_actions"][-1]["action_type"] == "Vertriebsanfrage"
    assert QUESTION in client.app.state.analysis_calls[-1] and reply in client.app.state.analysis_calls[-1]


@pytest.mark.parametrize("changed", ["request", "inventory"])
def test_concurrent_changes_reject_stale_analysis_before_any_automatic_csv_is_created(client, changed):
    url, _ = create_case(client)
    client.app.state.analysis_result = replace(RESULT, recommended_action="Materialbestellung")

    def mutate():
        with client.app.state.database.connect() as connection:
            if changed == "request":
                connection.execute("UPDATE service_requests SET request_text=request_text || ' Neue Kundenangabe.'")
            else:
                connection.execute("UPDATE inventory_items SET purchase_price='95' WHERE owner='alice'")

    before = saved(client)
    client.app.state.during_analysis = mutate
    assert client.post(url + "/analyze").status_code == 409
    after = saved(client)
    assert not after["service_actions"]
    assert after["audit_events"] == before["audit_events"]
    assert after["service_requests"][0]["status"] == "Erfasst"
    assert after["service_requests"][0]["processing_method"] == after["service_requests"][0]["selected_action"] == ""


def test_owner_and_repeat_analysis_guards_prevent_unapproved_automatic_processing(client):
    url, _ = create_case(client)
    before = saved(client)
    assert client.post(url + "/analyze", headers={"X-User": "bob"}).status_code == 404
    assert saved(client) == before and not client.app.state.analysis_calls
    analyze_case(client, url, recommended_action="Materialbestellung")
    before = saved(client)
    assert client.post(url + "/analyze").status_code == 409
    assert saved(client) == before
    assert len(client.app.state.analysis_calls) == 1


def test_failed_automatic_export_rolls_back_the_analysis_selection_action_and_audit_together(client, monkeypatch):
    url, _ = create_case(client)
    before = saved(client)
    client.app.state.analysis_result = replace(RESULT, recommended_action="Materialbestellung")

    audit = client.app.state.database.audit

    def fail_export(connection, request_id, actor, action, details=""):
        audit(connection, request_id, actor, action, details)
        if action == "Materialbestellung erstellt":
            raise RuntimeError("Simulierter Fehler beim Erstellen des Export-Snapshots")

    monkeypatch.setattr(client.app.state.database, "audit", fail_export)
    with pytest.raises(RuntimeError, match="Simulierter Fehler"):
        client.post(url + "/analyze")
    assert saved(client) == before
    assert len(client.app.state.analysis_calls) == 1


@pytest.mark.parametrize("claim_time", ["before", "during"])
def test_active_question_send_claim_blocks_reanalysis_before_automatic_csv_selection(client, claim_time):
    url, _ = create_case(client)
    analyze_case(client, url, inquiry_needed=True)
    assert client.post(url + "/review", data={**choice("inquire"), "intent": "inquire", "response_text": QUESTION}, follow_redirects=False).status_code == 303
    before = saved(client)
    question = before["service_actions"][0]
    assert question["status"] == "Versandbereit"
    assert before["service_requests"][0]["status"] == "Rückfrage offen"
    assert len(client.app.state.analysis_calls) == 1

    def claim_send():
        # Simulate only the independent mail worker's committed action claim.
        # The request, knowledge and inventory snapshots remain identical.
        with client.app.state.database.connect() as connection:
            connection.execute("UPDATE service_actions SET status='Wird versendet' WHERE id=?", (question["id"],))

    if claim_time == "before":
        claim_send()
    else:
        client.app.state.during_analysis = claim_send
    client.app.state.analysis_result = replace(RESULT, recommended_action="Materialbestellung", inquiry_needed=False)
    response = client.post(url + "/analyze", data={"replace": "true"}, follow_redirects=False)
    assert response.status_code == 409
    assert "versendet" in response.json()["detail"]
    before["service_actions"][0]["status"] = "Wird versendet"
    assert saved(client) == before
    assert len(client.app.state.analysis_calls) == (1 if claim_time == "before" else 2)
