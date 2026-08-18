import json

from app.analysis import analyze_requirements, heuristic_requirements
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

    monkeypatch.setattr("app.analysis.request.urlopen", lambda *args, **kwargs: FakeResponse())
    result = analyze_requirements(settings, [
        {"id": 1, "name": "Lastenheft.txt", "text": "Die Anlage muss sicher abschalten."}
    ])

    assert result.mode == "LiteLLM"
    assert result.warning is None
    assert result.requirements[0]["document_id"] == 1
    assert result.requirements[0]["category"] == "Material"
    assert result.requirements[0]["confidence"] == 0.91
