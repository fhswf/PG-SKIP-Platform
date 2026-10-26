from io import BytesIO
import json

import pytest

from app.config import Settings
from app.intelligence import AnalysisResult, analyze


def run_analysis(tmp_path, monkeypatch, source, entries=None, *, include=True, documents=None, **changes):
    model_result = {
        "category": "Ersatzteil", "priority": "normal", "spare_part_ref": "PN-001",
        "response_text": "Guten Tag, wir prüfen Ihre konkrete Anfrage fachlich.",
        "summary": "Der Kunde benötigt Unterstützung zu angefragtem Material.",
        "internal_note": "Anliegen: Materialbedarf prüfen. Keine Bestellung ausgelöst.",
        "recommended_action": "Materialbestellung", "inquiry_needed": False,
        "direct_solution": False, **changes,
    }
    if include:
        model_result["material_items"] = entries
    body = json.dumps({"choices": [{"message": {"content": json.dumps(model_result)}}]}).encode()
    monkeypatch.setattr("app.intelligence.request.urlopen", lambda *args, **kwargs: BytesIO(body))
    settings = Settings(tmp_path, tmp_path / "test.db", 1024, "alice", "http://gateway:4000", "key", "chat-model")
    result, _, _, _ = analyze(settings, "Kunde", "Materialanfrage", source, documents or [], [
        {"sku": "PN-001", "description": "Pneumatikset für zwei Spannmodule", "stock": 0, "unit": "SATZ"},
        {"sku": "DR-001", "description": "Filterdruckregler", "stock": 4, "unit": "STK"},
    ])
    assert result.mode == "LiteLLM + lokales RAG"
    return result


def item(evidence, *, sku="PN-001", quantity=1, unit="SATZ"):
    return {"sku": sku, "quantity": quantity, "unit": unit, "evidence": evidence}


def test_legacy_response_and_constructor_get_separate_empty_item_lists(tmp_path, monkeypatch):
    result = run_analysis(tmp_path, monkeypatch, "Bitte PN-001 prüfen.", include=False)
    assert result.material_items == []
    assert result.warning == ""
    first = AnalysisResult("Anfrage", "normal", "", "Antwort", "LLM", "", False)
    second = AnalysisResult("Anfrage", "normal", "", "Antwort", "LLM", "", False)
    first.material_items.append({"sku": "PN-001"})
    assert second.material_items == []


@pytest.mark.parametrize("evidence,quantity,unit", [
    ("Bitte einen Satz PN-001 bestellen.", 1, "SATZ"),
    ("Bitte zwei Sätze PN-001 bestellen.", 2, "SATZ"),
    ("Bitte 2 Satz PN-001 bestellen.", 2, "SATZ"),
    ("Bitte PN-001, Menge: 2 Satz bestellen.", 2, "SATZ"),
    ("Bitte 2 PN-001 bestellen.", 2, ""),
    ("Bitte zwei Pneumatiksets PN-001 bestellen.", 2, "SATZ"),
])
def test_explicit_quantities_are_grounded_in_actual_request(tmp_path, monkeypatch, evidence, quantity, unit):
    result = run_analysis(tmp_path, monkeypatch, evidence, [item(evidence, quantity=quantity, unit=unit)])
    assert result.material_items == [item(evidence, quantity=quantity, unit=unit)]
    assert result.warning == ""


def test_multiple_requested_articles_keep_distinct_quantities(tmp_path, monkeypatch):
    source = "Bitte zwei Sätze PN-001 und drei Stück DR-001 bestellen."
    items = [item("zwei Sätze PN-001", quantity=2), item("drei Stück DR-001", sku="DR-001", quantity=3, unit="STK")]
    result = run_analysis(tmp_path, monkeypatch, source, items)
    assert result.material_items == items


def test_abbreviated_piece_unit_is_supported(tmp_path, monkeypatch):
    source = "Bitte PN-001 prüfen und 3 Stk. DR-001 bestellen."
    result = run_analysis(tmp_path, monkeypatch, source, [item("3 Stk. DR-001", sku="DR-001", quantity=3, unit="Stk.")])
    assert result.material_items == [item("3 Stk. DR-001", sku="DR-001", quantity=3, unit="STK")]
    assert result.warning == ""


@pytest.mark.parametrize("source,quantity,unit", [
    ("Wir benötigen einen Satz PN-001 für zwei Spannmodule.", 2, "SATZ"),
    ("Bitte PN-001 für zwei Spannmodule prüfen.", 2, "STK"),
    ("Bitte das Set PN-001 prüfen. Es enthält zwei Spannmodule.", 2, "STK"),
    ("Bitte zwei Sätze PN-001 und drei Stück DR-001 bestellen.", 3, "SATZ"),
    ("Bitte PN-001 bestellen; Lagerbestand 4 Satz.", 4, "SATZ"),
    ("Bitte PN-001 bestellen.", 1, "SATZ"),
])
def test_unproven_quantities_become_null_and_require_review(tmp_path, monkeypatch, source, quantity, unit):
    result = run_analysis(tmp_path, monkeypatch, source, [item(source, quantity=quantity, unit=unit)])
    assert result.material_items[0]["quantity"] is None
    assert "Materialmenge" in result.warning
    assert "vor dem Bestellexport" in result.warning


def test_missing_quantity_stays_unknown_and_does_not_use_inventory_or_default_one(tmp_path, monkeypatch):
    source = "Bitte Pneumatikset PN-001 bestellen."
    result = run_analysis(tmp_path, monkeypatch, source, [{"sku": "PN-001", "unit": "", "evidence": source}])
    assert result.material_items == [item(source, quantity=None, unit="")]
    assert result.warning == ""


def test_quote_does_not_become_purchase_authorization(tmp_path, monkeypatch):
    source = "Bitte Preis für einen Satz PN-001 nennen. Noch keine Bestellung auslösen."
    result = run_analysis(tmp_path, monkeypatch, source, [item("einen Satz PN-001")], recommended_action="Vertriebsanfrage")
    assert result.recommended_action == "Vertriebsanfrage"
    assert result.direct_solution is False
    assert result.material_items[0]["quantity"] == 1


@pytest.mark.parametrize("quantity", [True, False, 0, -1, float("nan"), float("inf"), -float("inf"), "2", {}, []])
def test_invalid_quantity_is_discarded_with_visible_warning_and_valid_analysis_kept(tmp_path, monkeypatch, quantity):
    source = "Bitte 2 Satz PN-001 bestellen."
    result = run_analysis(tmp_path, monkeypatch, source, [item(source, quantity=quantity)])
    assert result.material_items == []
    assert "positive Materialmenge" in result.warning
    assert result.response_text.startswith("Guten Tag,")


@pytest.mark.parametrize("entries", [None, {}, "PN-001", [None], [{}]])
def test_malformed_optional_extraction_does_not_break_customer_analysis(tmp_path, monkeypatch, entries):
    result = run_analysis(tmp_path, monkeypatch, "Bitte PN-001 bestellen.", entries)
    assert result.material_items == []
    assert result.warning
    assert "key" not in result.warning


def test_article_only_from_rag_is_not_a_purchase_line(tmp_path, monkeypatch):
    source = "Bitte PN-001 für die pneumatische Vorrichtung prüfen."
    documents = [{"id": 2, "original_name": "Teile.txt", "extracted_text": "Die pneumatische Vorrichtung verwendet zwei Stück DR-001."}]
    result = run_analysis(tmp_path, monkeypatch, source,
                          [item("zwei Stück DR-001", sku="DR-001", quantity=2, unit="STK")], documents=documents)
    assert result.material_items == []
    assert "Kundenanfrage" in result.warning


@pytest.mark.parametrize("evidence", ["einen Satz PN-001", "Bitte zwei Sätze PN-001 bestellen."])
def test_evidence_must_be_an_unmodified_source_substring(tmp_path, monkeypatch, evidence):
    source = "Bitte einen Satz PN-001 bestellen." if evidence.startswith("Bitte zwei") else "Bitte 1 Satz PN-001 bestellen."
    result = run_analysis(tmp_path, monkeypatch, source, [item(evidence)])
    assert result.material_items == []
    assert "unveränderten Ausschnitt" in result.warning


def test_article_number_punctuation_is_significant(tmp_path, monkeypatch):
    source = "Bitte einen Satz PN-001-A bestellen, nicht PN-001."
    result = run_analysis(tmp_path, monkeypatch, source, [item("einen Satz PN-001-A", sku="PN-001")])
    assert result.material_items == []
    assert result.warning


def test_duplicate_article_positions_are_not_added_twice(tmp_path, monkeypatch):
    source = "Bitte 2 Satz PN-001 bestellen."
    result = run_analysis(tmp_path, monkeypatch, source, [item(source, quantity=2), item(source, quantity=2)])
    assert result.material_items == []
    assert "doppelte Materialpositionen" in result.warning


def test_prompt_separates_requested_quantity_from_inventory_and_kit_contents(tmp_path, monkeypatch):
    def respond(req, **kwargs):
        content = json.loads(req.data)["messages"][0]["content"]
        assert "material_items:" in content
        assert '"quantity": positive Zahl oder null' in content
        assert "Keine Defaultmenge 1" in content
        assert "Ein Satz für zwei Module bleibt ein Satz" in content
        assert "unveränderter zusammenhängender Originalausschnitt aus request" in content
        assert "Materialbestellung nur bei tatsächlichem Materialbedarf/Bestellauftrag" in content
        assert "sonst []" in content
        data = {"category": "Anfrage", "priority": "normal", "response_text": "Wir prüfen Ihre Anfrage.",
                "summary": "Der Kunde benötigt Unterlagen."}
        return BytesIO(json.dumps({"choices": [{"message": {"content": json.dumps(data)}}]}).encode())

    monkeypatch.setattr("app.intelligence.request.urlopen", respond)
    settings = Settings(tmp_path, tmp_path / "test.db", 1024, "alice", "http://gateway:4000", "key", "chat-model")
    assert analyze(settings, "", "", "Bitte Unterlagen senden.", [], [])[0].material_items == []


def test_compact_prompt_keeps_all_requested_positions_without_example_article_bias_in_one_call(tmp_path, monkeypatch):
    source = "Bitte 2 Satz Pneumatikset PN-001 und 1 Stueck Filterdruckregler DR-001 bestellen."
    entries = [item("2 Satz Pneumatikset PN-001", quantity=2),
               item("1 Stueck Filterdruckregler DR-001", sku="DR-001", quantity=1, unit="STK")]
    calls = []

    def respond(req, **kwargs):
        calls.append(req)
        prompt = json.loads(req.data)
        final_check = prompt["messages"][0]["content"]
        assert len(final_check) < 6000
        assert "Alle angefragten Positionen mit eigener Menge aufnehmen" in final_check
        assert "Hintergrundartikel oder Set-Komponenten" in final_check
        assert "PN-001" not in final_check and "DR-001" not in final_check
        assert json.loads(prompt["messages"][1]["content"])["request"] == source
        result = {"category": "Ersatzteil", "priority": "normal", "response_text": "Wir prüfen Ihren konkreten Bedarf.",
                  "summary": "Der Kunde benötigt zwei Sätze PN-001 und einen Filterdruckregler DR-001.", "material_items": entries}
        return BytesIO(json.dumps({"choices": [{"message": {"content": json.dumps(result)}}]}).encode())

    monkeypatch.setattr("app.intelligence.request.urlopen", respond)
    settings = Settings(tmp_path, tmp_path / "test.db", 1024, "alice", "http://gateway:4000", "key", "chat-model")
    result = analyze(settings, "", "", source, [], [])[0]
    assert len(calls) == 1
    assert result.material_items == entries
    assert result.warning == ""
