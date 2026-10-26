from io import BytesIO
import json

import pytest

from app.intelligence.analysis import analyze_requirements, classify_category, heuristic_requirements
from app.config import Settings


def test_heuristic_requirements_keep_source_reference():
    results = heuristic_requirements([
        {"id": 7, "name": "Lastenheft.txt", "text": "Die Anlage muss 200 Teile pro Stunde verarbeiten.\nLiefertermin ist der 10. Mai."}
    ])

    assert len(results) == 2
    assert results[0]["document_id"] == 7
    assert "Lastenheft.txt, Zeile 1" == results[0]["source_locator"]
    assert results[0]["category"] == "Material"
    assert results[1]["category"] == "Kaufmännische Anforderung"


def test_heuristic_coverage_includes_table_rows_and_customer_contributions():
    results = heuristic_requirements([{
        "id": 3,
        "name": "Vorgaben.txt",
        "text": (
            "Termine\n"
            "Die Lieferung muss bis Oktober erfolgen.\n"
            "20 | HMI-15 | Bedienpanel | 1 | Stk. | deutsch und englisch\n"
            "Verpackungsmaterialien werden kundenseitig bereitgestellt."
        ),
    }])

    texts = {item["text"] for item in results}
    assert "Termine" not in texts
    assert len(results) == 3
    assert any(text.startswith("20 | HMI-15") for text in texts)


def test_analysis_reports_rule_based_mode_without_api_key(tmp_path):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024, "test@example.org", "http://unused", "", "chat-model")

    result = analyze_requirements(settings, [
        {"id": 1, "name": "Lastenheft.txt", "text": "Die Anlage muss sicher abschalten."}
    ])

    assert result.mode == "Regelbasiert"
    assert result.warning == "LITELLM_API_KEY ist nicht konfiguriert."
    assert result.requirements[0]["confidence"] == 0.55


def test_analysis_reports_litellm_mode_for_valid_response(tmp_path, monkeypatch):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024, "test@example.org", "http://litellm", "secret", "chat-model")
    model_json = json.dumps([{
            "document_id": "Lastenheft.txt",
            "category": "Technisch",
            "text": "Die Anlage muss sicher abschalten.",
            "source_locator": "Lastenheft.txt, Zeile 1",
            "confidence": 0.91,
            "kind": "Anforderung",
        }])
    response_body = json.dumps({
        "choices": [{"message": {"content": f"Hier ist das Ergebnis:\n```json\n{model_json}\n```\nBitte fachlich prüfen."}}]
    }).encode()

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return response_body

    monkeypatch.setattr('app.intelligence.analysis.request.urlopen', lambda *args, **kwargs: FakeResponse())
    result = analyze_requirements(settings, [
        {"id": 1, "name": "Lastenheft.txt", "text": "Die Anlage muss sicher abschalten."}
    ])

    assert result.mode == "LiteLLM"
    assert result.warning is None
    assert result.requirements[0]["document_id"] == 1
    assert result.requirements[0]["category"] == "Material"
    assert result.requirements[0]["confidence"] == 0.91


def _analyze_model_facts(tmp_path, monkeypatch, source, facts):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024, "alice", "http://litellm", "test-key", "chat-model")
    body = json.dumps({"choices": [{"message": {"content": json.dumps(facts)}}]}).encode()
    monkeypatch.setattr("app.intelligence.analysis.request.urlopen", lambda *args, **kwargs: BytesIO(body))
    return analyze_requirements(settings, [{"id": 1, "name": "Kunde.txt", "text": source}]).requirements


def test_successful_model_extraction_is_not_supplemented_from_other_source_facts(tmp_path, monkeypatch):
    selected = {"document_id": 1, "category": "Material", "text": "Die Anlage muss sicher abschalten.",
                "source_locator": "Kunde.txt, ZEILE 1", "confidence": .91, "kind": "Anforderung"}
    body = json.dumps({"choices": [{"message": {"content": json.dumps([selected])}}]}).encode()
    monkeypatch.setattr("app.intelligence.analysis.request.urlopen", lambda *args, **kwargs: BytesIO(body))
    settings = Settings(tmp_path, tmp_path / "test.db", 1024, "alice", "http://unused", "test-key", "chat-model")
    result = analyze_requirements(settings, [{
        "id": 1, "name": "Kunde.txt",
        "text": selected["text"] + "\nDie Anlage muss 200 Teile pro Stunde verarbeiten.",
    }])

    assert result.requirements == [selected]
    assert result.mode == "LiteLLM"
    assert result.warning is None


@pytest.mark.parametrize(("source", "model_text", "kind"), [
    ("Eine festgelegte Ausführung gemäß KD-002. Keine Alternativvarianten oder optionalen Lieferpositionen.",
     "Offen: Alternativvarianten oder optionale Lieferpositionen.", "Klärungspunkt"),
    ("Versand, Reise und Montage an unserem Standort sind nicht Bestandteil der Anfrage.",
     "Versand, Reise und Montage an unserem Standort sind Bestandteil der Anfrage.", "Anforderung"),
    ("Versand, Reise und Montage beim Kunden entfallen.",
     "Offen: Versand, Reise und Montage beim Kunden.", "Klärungspunkt"),
    ("Kein Kompressor zu liefern.", "Kompressor ist zu liefern.", "Anforderung"),
])
def test_explicit_customer_exclusions_cannot_become_positive_scope_or_open_questions(tmp_path, monkeypatch, source, model_text, kind):
    facts = [{"document_id": 1, "text": model_text, "kind": kind,
              "source_locator": "Kunde.txt, ZEILE 1", "confidence": .9}]
    requirements = _analyze_model_facts(tmp_path, monkeypatch, source, facts)
    corrected = requirements[0]
    assert corrected["kind"] == "Anforderung"
    assert corrected["text"] in source
    assert not corrected["text"].startswith("Offen:")
    assert any(word in corrected["text"].lower() for word in ("keine", "kein ", "nicht", "entfallen"))


def test_similar_positive_and_negative_requirements_are_both_retained(tmp_path, monkeypatch):
    source = "Die Anlage muss Teile automatisch zuführen.\nDie Anlage darf Teile nicht automatisch zuführen."
    facts = [{"document_id": 1, "text": text, "kind": "Anforderung",
              "source_locator": f"Kunde.txt, ZEILE {n}", "confidence": .9}
             for n, text in enumerate(source.splitlines(), 1)]
    requirements = _analyze_model_facts(tmp_path, monkeypatch, source, facts)
    assert {fact["text"] for fact in requirements} == set(source.splitlines())


def test_genuine_unanswered_questions_are_not_converted_to_exclusions(tmp_path, monkeypatch):
    source = "Keine Angaben zum Liefertermin.\nVersand, Reise und Montage beim Kunden entfallen."
    facts = [{"document_id": 1, "text": "Offen: Liefertermin festlegen.", "kind": "Klärungspunkt",
              "source_locator": "Kunde.txt, ZEILE 1", "confidence": .9}]
    requirements = _analyze_model_facts(tmp_path, monkeypatch, source, facts)
    assert len(requirements) == 1
    assert requirements[0]["text"] == facts[0]["text"]
    assert requirements[0]["kind"] == "Klärungspunkt"


def test_exclusion_repair_is_limited_to_the_cited_source_lines(tmp_path, monkeypatch):
    source = "Keine Alternativvarianten oder optionalen Lieferpositionen.\nDie Abnahme ist offen."
    facts = [{"document_id": 1, "text": "Offen: Alternativvarianten oder optionale Lieferpositionen.",
              "kind": "Klärungspunkt", "source_locator": "Kunde.txt, ZEILE 2", "confidence": .9}]
    requirements = _analyze_model_facts(tmp_path, monkeypatch, source, facts)
    assert len(requirements) == 1
    assert requirements[0]["kind"] == "Klärungspunkt"
    assert requirements[0]["text"] == facts[0]["text"]


def test_source_scope_keeps_component_relation_with_reordered_columns_and_arbitrary_identifiers(tmp_path, monkeypatch):
    source = ("[Tabelle: Bedarf]\n"
              "Einheit | Technische Vorgabe | Menge | Bestandteil | Kategorie | Position\n"
              "Stück | Edelstahl, 80 mm | 3 | Aufnahmebolzen | Lieferumfang | CUSTOM-4711\n"
              "Stück | Edelstahl, 80 mm | 4 | Führungsbolzen | Lieferumfang | OTHER-815")
    facts = [{"document_id": 1, "text": "Edelstahl, 80 mm", "kind": "Anforderung",
              "source_locator": f"Kunde.txt, ZEILE {n}", "confidence": .9} for n in (3, 4)]
    requirements = _analyze_model_facts(tmp_path, monkeypatch, source, facts)
    assert {fact["text"] for fact in requirements} == set(source.splitlines()[2:])


def test_genuine_component_question_survives_restoring_structured_source_row(tmp_path, monkeypatch):
    source = ("Position | Kategorie | Bestandteil | Menge | Einheit | Technische Vorgabe\n"
              "C-1 | Lieferumfang | Grundplatte | 1 | Stück | Aluminium, 80 mm")
    facts = [{"document_id": 1, "text": "Offen: Welche Oberflächenbehandlung erhält die Grundplatte?",
              "kind": "Klärungspunkt", "source_locator": "Kunde.txt, ZEILE 2", "confidence": .9}]
    requirements = _analyze_model_facts(tmp_path, monkeypatch, source, facts)
    assert len(requirements) == 1
    assert requirements[0]["text"] == facts[0]["text"]
    assert requirements[0]["kind"] == "Klärungspunkt"


def test_technical_exclusion_is_available_to_writer_without_reclassifying_saved_categories(tmp_path, monkeypatch):
    source = "Versand, Reise und Montage beim Kunden entfallen."
    facts = [{"document_id": 1, "text": source, "category": "Kaufmännische Anforderung",
              "kind": "Anforderung", "source_locator": "Kunde.txt, ZEILE 1", "confidence": .9}]
    requirements = _analyze_model_facts(tmp_path, monkeypatch, source, facts)
    assert requirements[0]["category"] == "Material"
    # Existing saved categories remain unchanged during application initialization.
    assert classify_category(source, "Kaufmännische Anforderung") == "Kaufmännische Anforderung"
    shipping_only = "Versand ist nicht enthalten."
    assert classify_category(shipping_only, "Kaufmännische Anforderung") == "Kaufmännische Anforderung"


def test_rule_fallback_ignores_simulation_and_keeps_original_line_numbers():
    requirements = heuristic_requirements([{'id': 1, 'name': 'Lastenheft', 'text': 'Titel\n\nSIMULATION - FREI ERFUNDEN\nDie Anlage muss sicher sein.\n\x7f Schutzumhausung mit zwei Türen.'}])
    assert len(requirements) == 2
    assert requirements[0]['source_locator'].endswith('Zeile 4')
    assert heuristic_requirements([{'id': 1, 'name': 'Titel', 'text': 'Technisches Lastenheft NG 42\nSIMULATION - FREI ERFUNDEN'}]) == []
