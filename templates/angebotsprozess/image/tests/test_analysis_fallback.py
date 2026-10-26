from io import BytesIO
import json

import pytest

from app.config import Settings
from app.intelligence import analysis


def settings(tmp_path):
    return Settings(tmp_path, tmp_path / "test.db", 1024, "alice", "http://litellm", "test-key", "chat-model")


def fact(document, text, line=1):
    return {"document_id": document["id"], "text": text, "category": "Material",
            "source_locator": f"{document['name']}, ZEILE {line}", "confidence": .9,
            "kind": "Anforderung"}


def model_response(monkeypatch, parsed):
    body = json.dumps({"choices": [{"message": {"content": json.dumps(parsed)}}]}).encode()
    monkeypatch.setattr(analysis.request, "urlopen", lambda *args, **kwargs: BytesIO(body))


def test_successful_empty_model_array_does_not_activate_rules(tmp_path, monkeypatch):
    document = {"id": 1, "name": "Kunde.txt", "text": "Die Anlage muss sicher abschalten."}
    model_response(monkeypatch, [])

    def unexpected_rules(documents):
        pytest.fail("Successful LLM analysis must not invoke heuristic extraction")

    monkeypatch.setattr(analysis, "heuristic_requirements", unexpected_rules)
    result = analysis.analyze_requirements(settings(tmp_path), [document])
    assert result.requirements == []
    assert result.mode == "LiteLLM"
    assert result.warning is None


@pytest.mark.parametrize("parsed", [[{}], [None], [{"document_id": 999, "text": "Unbekannte Quelle"}]])
def test_nonempty_unusable_model_items_still_activate_error_fallback(tmp_path, monkeypatch, parsed):
    document = {"id": 1, "name": "Kunde.txt", "text": "Die Anlage muss sicher abschalten."}
    model_response(monkeypatch, parsed)
    result = analysis.analyze_requirements(settings(tmp_path), [document])
    assert [item["text"] for item in result.requirements] == [document["text"]]
    assert result.mode == "Regelbasiert"
    assert "keine verwendbaren Anforderungen" in result.warning


def test_only_failed_document_receives_rules_while_successful_omissions_stay_omitted(tmp_path, monkeypatch):
    successful = {"id": 1, "name": "Technik.txt", "text": "Die Anlage muss sicher abschalten.\nDie Anlage soll leise sein."}
    failed = {"id": 2, "name": "Termin.txt", "text": "Die Lieferung muss bis Oktober erfolgen."}

    def request_chunk(config, document, chunk):
        if document["id"] == failed["id"]:
            raise RuntimeError("Verbindung unterbrochen")
        return [fact(document, document["text"].splitlines()[0])]

    monkeypatch.setattr(analysis, "_request_chunk", request_chunk)
    result = analysis.analyze_requirements(settings(tmp_path), [successful, failed])
    assert [(item["document_id"], item["text"]) for item in result.requirements] == [
        (1, successful["text"].splitlines()[0]), (2, failed["text"]),
    ]
    assert result.mode == "LiteLLM + regelbasierter Ersatz"
    assert "Nur diese Abschnitte" in result.warning
    assert "Termin.txt (Abschnitt 1): Verbindung unterbrochen" in result.warning


def test_failed_chunk_uses_original_table_header_and_source_lines_without_successful_neighbors(tmp_path, monkeypatch):
    rows = [f"POS-{n} | Lieferumfang | Aufnahme {n} | {n} | Stück | Edelstahl, Kanten vollständig entgratet und Oberfläche geschliffen."
            for n in (1, 2, 3)]
    document = {"id": 7, "name": "Spezifikation.xlsx", "text": "\n".join([
        "[Tabelle: Bedarf]", "Position | Kategorie | Bestandteil | Menge | Einheit | Technische Vorgabe", *rows,
    ])}
    monkeypatch.setattr(analysis, "MAX_CHUNK_CHARS", 100)

    def request_chunk(config, source, chunk):
        if "POS-2" in chunk:
            raise RuntimeError("Zeitüberschreitung")
        if "POS-1" in chunk:
            return [fact(source, rows[0], 3)]
        return []

    monkeypatch.setattr(analysis, "_request_chunk", request_chunk)
    result = analysis.analyze_requirements(settings(tmp_path), [document])
    assert [item["text"] for item in result.requirements] == rows[:2]
    replacement = result.requirements[1]
    assert replacement["document_id"] == 7
    assert replacement["category"] == "Material"
    assert replacement["source_locator"] == "Spezifikation.xlsx, Zeile 4"
    assert result.mode == "LiteLLM + regelbasierter Ersatz"


def test_successful_empty_chunk_remains_empty_when_another_chunk_fails(tmp_path, monkeypatch):
    document = {"id": 1, "name": "Zeile 1.txt", "text": "Die Anlage muss sicher abschalten.\nDie Lieferung muss bis Oktober erfolgen."}
    monkeypatch.setattr(analysis, "MAX_CHUNK_CHARS", 60)

    def request_chunk(config, source, chunk):
        if "ZEILE 2:" in chunk:
            raise RuntimeError("Gateway nicht erreichbar")
        return []

    monkeypatch.setattr(analysis, "_request_chunk", request_chunk)
    result = analysis.analyze_requirements(settings(tmp_path), [document])
    assert [item["text"] for item in result.requirements] == [document["text"].splitlines()[1]]
    assert result.requirements[0]["source_locator"] == "Zeile 1.txt, Zeile 2"
    assert result.mode == "LiteLLM + regelbasierter Ersatz"


def test_all_failed_chunks_keep_original_references_and_real_errors(tmp_path, monkeypatch):
    documents = [
        {"id": 1, "name": "Technik.txt", "text": "Die Anlage muss sicher abschalten."},
        {"id": 2, "name": "Termin.txt", "text": "Überschrift\nDie Lieferung muss bis Oktober erfolgen."},
    ]

    def request_chunk(config, source, chunk):
        raise RuntimeError("Gateway nicht erreichbar")

    monkeypatch.setattr(analysis, "_request_chunk", request_chunk)
    result = analysis.analyze_requirements(settings(tmp_path), documents)
    assert result.mode == "Regelbasiert"
    assert [item["source_locator"] for item in result.requirements] == ["Technik.txt, Zeile 1", "Termin.txt, Zeile 2"]
    assert "Technik.txt (Abschnitt 1): Gateway nicht erreichbar" in result.warning
    assert "Termin.txt (Abschnitt 1): Gateway nicht erreichbar" in result.warning
