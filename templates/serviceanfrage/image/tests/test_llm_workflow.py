from dataclasses import replace
from io import BytesIO
import json

import pytest

from app.config import Settings
from app.intelligence import AnalysisResult, analyze


ANSWER = "Guten Tag, vielen Dank für Ihre Anfrage. Die Planung des Wartungseinsatzes ist noch abzustimmen."
QUESTION = "Guten Tag, an welchem Standort soll die Wartung stattfinden? Diese Angabe wird für die Einsatzplanung benötigt."
INTERNAL = "Anliegen: Wartung vor Ort.\nBekannte Angaben: Pneumatische Spannvorrichtung.\nOffene Angaben: Einsatzort.\nNächster Schritt: Standort erfragen, dann Einsatz planen."


def settings_for(tmp_path):
    return Settings(tmp_path, tmp_path / "test.db", 1024, "alice", "http://gateway:4000", "test-key", "chat-model")


def model_result(**changes):
    return {
        "category": "Wartung", "priority": "normal", "spare_part_ref": "",
        "summary": "Der Kunde wünscht einen Wartungseinsatz für seine Spannvorrichtung.",
        "response_text": ANSWER, "inquiry_text": QUESTION, "internal_note": INTERNAL,
        "direct_solution": False, "recommended_action": "Wartungsauftrag", "inquiry_needed": True,
        "inquiry_reason": "Der Einsatzort fehlt für die Planung.", **changes,
    }


def respond_with(monkeypatch, result, captured=None):
    def respond(req, timeout):
        if captured is not None:
            captured.append(json.loads(req.data))
        return BytesIO(json.dumps({"choices": [{"message": {"content": json.dumps(result)}}]}).encode())
    monkeypatch.setattr("app.intelligence.request.urlopen", respond)


def run(tmp_path):
    return analyze(settings_for(tmp_path), "Demo Gehäusetechnik", "Wartung",
                   "Bitte warten Sie unsere pneumatische Spannvorrichtung vor Ort.", [], [])[0]


def test_answer_question_and_internal_handoff_remain_distinct_drafts(tmp_path, monkeypatch):
    respond_with(monkeypatch, model_result())
    result = run(tmp_path)
    assert result.mode == "LiteLLM + lokales RAG"
    assert result.warning == ""
    assert result.response_text == ANSWER
    assert result.inquiry_text == QUESTION
    assert result.internal_note == INTERNAL
    assert result.inquiry_text not in result.response_text
    assert result.internal_note not in result.inquiry_text
    assert result.inquiry_needed is True
    assert result.direct_solution is False


@pytest.mark.parametrize("inquiry_needed", [False, None])
def test_no_customer_question_is_exposed_without_an_explicit_need(tmp_path, monkeypatch, inquiry_needed):
    respond_with(monkeypatch, model_result(inquiry_needed=inquiry_needed))
    result = run(tmp_path)
    assert result.mode == "LiteLLM + lokales RAG"
    assert result.inquiry_needed is inquiry_needed
    assert result.inquiry_text == ""


@pytest.mark.parametrize("inquiry_needed,expected", [(True, ANSWER), (False, ""), (None, "")])
def test_legacy_model_without_separate_question_keeps_only_explicit_inquiry_draft(tmp_path, monkeypatch, inquiry_needed, expected):
    response = model_result(inquiry_needed=inquiry_needed)
    del response["inquiry_text"]
    respond_with(monkeypatch, response)
    result = run(tmp_path)
    assert result.mode == "LiteLLM + lokales RAG"
    assert result.response_text == ANSWER
    assert result.inquiry_text == expected


@pytest.mark.parametrize("question", [None, ["Einsatzort?"], {"question": "Einsatzort?"}, "X" * 6001])
def test_invalid_separate_question_causes_visible_safe_fallback(tmp_path, monkeypatch, question):
    respond_with(monkeypatch, model_result(inquiry_text=question))
    result = run(tmp_path)
    assert result.mode == "Regelbasiert + lokales RAG"
    assert "gültige Kundenrückfrage" in result.warning
    assert result.inquiry_needed is None
    assert result.inquiry_text == ""


def test_question_limit_accepts_exactly_6000_characters_and_strips_whitespace(tmp_path, monkeypatch):
    question = "Einsatzort? " + "A" * (6000 - len("Einsatzort? "))
    respond_with(monkeypatch, model_result(inquiry_text="  " + question + "\n"))
    result = run(tmp_path)
    assert result.mode == "LiteLLM + lokales RAG"
    assert result.inquiry_text == question


@pytest.mark.parametrize("question", ["Das Teil ist verfügbar.", "Der Lagerbestand ist 999.", "Der Artikel ist auf Lager."])
def test_separate_customer_question_cannot_smuggle_invented_inventory_claims(tmp_path, monkeypatch, question):
    respond_with(monkeypatch, model_result(inquiry_text=question))
    result = run(tmp_path)
    assert result.mode == "Regelbasiert + lokales RAG"
    assert "Bestandsaussagen" in result.warning
    assert result.inquiry_text == ""
    assert "999" not in result.response_text


def test_fallback_does_not_present_a_question_or_decision_as_model_generated(tmp_path):
    result = analyze(replace(settings_for(tmp_path), litellm_enabled=False), "", "Wartung",
                     "Bitte unsere Anlage warten.", [], [])[0]
    assert result.mode == "Regelbasiert + lokales RAG"
    assert result.inquiry_needed is None
    assert result.inquiry_text == ""
    legacy = AnalysisResult("Anfrage", "normal", "", "Antwort", "LiteLLM", "", False,
                            "Kurzfassung", "Interne Übergabe", "Support-Ticket", True, "Information fehlt")
    assert legacy.inquiry_reason == "Information fehlt"
    assert legacy.inquiry_text == ""


def test_supplier_perspective_and_quote_vs_order_are_in_system_prompt_not_customer_data(tmp_path, monkeypatch):
    customer_request = "Wir benötigen ein Pneumatikset PN-001. Bitte nennen Sie Preis und Lieferzeit; noch keine Bestellung."
    answer = "Guten Tag, vielen Dank für Ihre Anfrage zum Pneumatikset PN-001. Preis und Lieferzeit sind noch zu prüfen."
    internal = "Anliegen: Angebotsanfrage für PN-001.\nNächster Schritt: Vertrieb prüft Preis und Lieferzeit; keine Bestellfreigabe."
    captured = []
    respond_with(monkeypatch, model_result(category="Ersatzteil", response_text=answer, inquiry_text="",
                                          internal_note=internal, recommended_action="Vertriebsanfrage",
                                          inquiry_needed=False, inquiry_reason="Der Artikel und das Anliegen sind eindeutig.",
                                          spare_part_ref="PN-001"), captured)
    result, _, status, _ = analyze(settings_for(tmp_path), "Kunde", "Angebot Pneumatikset", customer_request, [],
                                  [{"sku": "PN-001", "description": "Pneumatikset", "stock": 0, "unit": "SATZ"}])
    assert result.mode == "LiteLLM + lokales RAG"
    assert result.recommended_action == "Vertriebsanfrage"
    assert result.inquiry_text == ""
    assert customer_request not in result.response_text
    assert "Preis und Lieferzeit sind noch zu prüfen" in result.response_text
    assert status == "nicht verfügbar"
    assert "derzeit nicht auf Lager" in result.response_text
    system, user = captured[0]["messages"]
    assert "Serviceteam eines Maschinenlieferanten" in system["content"]
    assert "Antwortentwurf VOM Serviceteam AN den Kunden" in system["content"]
    assert "Rückfragen gehören in inquiry_text" in system["content"]
    assert "Vertriebsanfrage bei Preis-/Angebots-/Lieferzeitanfrage ohne Bestellauftrag" in system["content"]
    assert "Materialbestellung nur bei tatsächlichem Materialbedarf/Bestellauftrag" in system["content"]
    assert "inquiry_text: bei inquiry_needed=true" in system["content"]
    assert "direct_solution: bool. Nur true, wenn belegte Informationen das Anliegen bereits vollständig beantworten" in system["content"]
    assert json.loads(user["content"])["request"] == customer_request
