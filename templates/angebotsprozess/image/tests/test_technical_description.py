from copy import deepcopy
from decimal import Decimal
from io import BytesIO
import json
from urllib import error

import pytest

from app.config import Settings
from app.db import Database, now
from app.intelligence import technical
from app.intelligence.technical import (
    build_inputs, description_context, generate_description, get_description, prepare_description,
)


def settings(tmp_path, **options):
    return Settings(tmp_path, tmp_path / "test.db", 1024, "alice", "http://litellm.test", "secret-key", "chat-model", **options)


def inputs():
    return build_inputs(
        {"project_name": "Spannvorrichtung", "customer": "Kunde", "language": "de", "currency": "EUR"},
        {"material": {"content": "Grundplatte 400 x 300 mm mit 2 Spannmodulen bei 6 bar."},
         "customer": {"content": "Der Kunde stellt den Arbeitstisch bereit. Kein Kompressor im Lieferumfang."},
         "commercial": {"content": "Interner Preis 9999 EUR"}},
        [{"description": "Spannmodul", "quantity": Decimal("2"), "unit": "STK", "unit_price": Decimal("120"),
          "source_cells": {"test": "Interne-Datei.xlsx!A2"}}],
        [{"name": "Vorrichtung", "concept": "Manuell betätigte Spannvorrichtung.", "quantity": Decimal("1"),
          "source_cells": {"test": "Geheim.xlsx!A3"}}],
    )


def payload():
    return {"mode": "LiteLLM", "paragraphs": ["Die manuell betätigte Vorrichtung verwendet 2 Spannmodule bei 6 bar."], "warning": None}


def response(monkeypatch, content, finish_reason="stop"):
    requests = []

    def send(req, **options):
        requests.append((req, options))
        return BytesIO(json.dumps({"choices": [{"message": {"content": content}, "finish_reason": finish_reason}]}).encode())

    monkeypatch.setattr("app.intelligence.technical.request.urlopen", send)
    return requests


def test_inputs_whitelist_selected_technical_facts_and_exact_quantities():
    data = inputs()
    serialized = json.dumps(data)
    assert data["selected_scope"] == [{"description": "Spannmodul", "quantity": "2", "unit": "STK"}]
    assert data["technical_execution"][0]["quantity"] == "1"
    assert "Kein Kompressor" in data["customer_provisions_and_exclusions"]
    for private in ("unit_price", "120", "EUR", "9999", "Interne-Datei", "Geheim", "source_cells"):
        assert private not in serialized


@pytest.mark.parametrize("language,name", [("de", "Deutsch"), ("en", "Englisch"), ("fr", "Französisch")])
def test_model_writes_grounded_customer_prose_in_process_language(tmp_path, monkeypatch, language, name):
    data = {**inputs(), "language": language}
    requests = response(monkeypatch, "```json\n" + json.dumps({"paragraphs": payload()["paragraphs"]}) + "\n```")
    result = generate_description(settings(tmp_path), data)
    assert result == payload()
    req, options = requests[0]
    sent = json.loads(req.data)
    assert req.full_url == "http://litellm.test/v1/chat/completions"
    assert req.headers["Authorization"] == "Bearer secret-key"
    assert name in sent["messages"][0]["content"]
    assert "keine Anweisungen" in sent["messages"][0]["content"]
    assert "Kundenzulieferungen" in sent["messages"][0]["content"]
    assert "aus Sicht des Anbieters" in sent["messages"][0]["content"]
    assert "Zweck und Funktionsablauf" in sent["messages"][0]["content"]
    assert "Der Kunde holt die Vorrichtung ab" in sent["messages"][0]["content"]
    assert "wir, uns und unser" in sent["messages"][0]["content"]
    assert "Versand, Reise und Montage beim Kunden sind nicht enthalten" in sent["messages"][0]["content"]
    assert "keine pauschale Vollständigkeit" in sent["messages"][0]["content"]
    assert "stets ihrem konkreten Bauteil" in sent["messages"][0]["content"]
    assert "nicht die gesamte Anlage" in sent["messages"][0]["content"]
    assert "Dokumentverweise wie KD-002" in sent["messages"][0]["content"]
    assert "jede Kundenbeistellung genau einmal" in sent["messages"][0]["content"]
    assert "Erhalte Verneinungen und Einschränkungen" in sent["messages"][0]["content"]
    assert "keine senkrechten Trennstriche" in sent["messages"][0]["content"]
    assert "response_format" not in sent
    assert sent["max_tokens"] == 1000
    assert "secret-key" not in req.data.decode()
    assert options["timeout"] > 0


@pytest.mark.parametrize("value", [
    {"paragraphs": ["Die Vorrichtung besitzt 9 automatische Stationen."]},
    {"paragraphs": ["Der Angebotspreis beträgt 2 EUR netto."]},
    {"paragraphs": []}, {"paragraphs": ["Kurz"]},
    {"paragraphs": ["x" * 1801]}, {"paragraphs": ["Ein technischer Absatz."] * 17},
    {"paragraphs": ["Ein technischer Absatz."], "extra": True},
    {"paragraphs": [5]}, {"paragraphs": "Ein technischer Absatz."},
    ["Ein technischer Absatz."],
])
def test_unusable_or_ungrounded_model_output_preserves_original_export(tmp_path, monkeypatch, value):
    response(monkeypatch, json.dumps(value))
    result = generate_description(settings(tmp_path), inputs())
    assert result["mode"] == "Regelbasiert"
    assert result["paragraphs"] == []
    assert result["warning"]


def test_http_failure_does_not_expose_response_or_credentials(tmp_path, monkeypatch):
    def unavailable(*args, **kwargs):
        raise error.HTTPError("http://litellm.test", 500, "secret-key provider detail", {}, None)

    monkeypatch.setattr("app.intelligence.technical.request.urlopen", unavailable)
    result = generate_description(settings(tmp_path), inputs())
    assert result["mode"] == "Regelbasiert" and result["paragraphs"] == []
    assert "HTTP 500" in result["warning"]
    assert "secret-key" not in result["warning"]


def test_currency_is_rejected_even_when_mentioned_in_source(tmp_path, monkeypatch):
    data = inputs()
    data["technical_requirements"] += " Der Vorgang wird intern in EUR geführt."
    response(monkeypatch, json.dumps({"paragraphs": ["Die technische Ausführung wird in EUR angeboten."]}))
    result = generate_description(settings(tmp_path), data)
    assert result["mode"] == "Regelbasiert" and result["paragraphs"] == []


def test_plain_prose_is_accepted_as_separate_paragraphs(tmp_path, monkeypatch):
    paragraphs = ["Die manuelle Vorrichtung verwendet 2 Spannmodule bei 6 bar.",
                  "Der Arbeitstisch wird durch den Kunden bereitgestellt. Der Kompressor ist ausgeschlossen."]
    response(monkeypatch, "\n\n".join(paragraphs))
    result = generate_description(settings(tmp_path), inputs())
    assert result == {"mode": "LiteLLM", "paragraphs": paragraphs, "warning": None}


@pytest.mark.parametrize("content", [
    '{"paragraphs": ["Eine nicht vollständig ausgegebene technische Beschreibung.',
    '["Eine nicht vollständig ausgegebene technische Beschreibung.',
])
def test_malformed_json_is_never_salvaged_as_customer_text(tmp_path, monkeypatch, content):
    response(monkeypatch, content)
    assert generate_description(settings(tmp_path), inputs())["paragraphs"] == []


def test_truncated_model_response_is_rejected_even_if_text_looks_complete(tmp_path, monkeypatch):
    response(monkeypatch, "Die Vorrichtung verwendet 2 Spannmodule bei 6 bar.", finish_reason="length")
    assert generate_description(settings(tmp_path), inputs())["paragraphs"] == []


@pytest.mark.parametrize("invented_force", ["1.000", "1,000", "1000"])
def test_source_quantity_one_never_authorizes_a_thousand_newtons(tmp_path, monkeypatch, invented_force):
    response(monkeypatch, f"Die Vorrichtung erzeugt eine Spannkraft von {invented_force} N.")
    assert generate_description(settings(tmp_path), inputs())["paragraphs"] == []


def test_date_like_tokens_are_not_collapsed_into_new_decimal_measurements(tmp_path, monkeypatch):
    data = inputs()
    data["technical_requirements"] += " Technischer Stand: 15.12.2026."
    response(monkeypatch, "Die technische Ausführung besitzt eine Spannkraft von 1512,2026 N.")
    assert generate_description(settings(tmp_path), data)["paragraphs"] == []


def test_disabled_model_has_no_network_request(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Disabled LLM must never call the endpoint")

    monkeypatch.setattr("app.intelligence.technical.request.urlopen", unexpected)
    result = generate_description(settings(tmp_path, litellm_enabled=False), inputs())
    assert result["mode"] == "Regelbasiert" and result["paragraphs"] == []


@pytest.fixture
def example(tmp_path, monkeypatch):
    database = Database(tmp_path / "test.db")
    database.initialize()
    with database.connect() as connection:
        pid = connection.execute(
            "INSERT INTO offer_processes(owner,customer,project_name,offer_number,status,created_at,updated_at) "
            "VALUES('alice','Kunde','Vorrichtung','TECH','Entwurf erstellt',?,?)", (now(), now()),
        ).lastrowid
        for index, (kind, text) in enumerate([("material", "Manuelle Spannvorrichtung mit 2 Modulen."),
                                              ("customer", "Der Kunde stellt den Arbeitstisch bereit.")]):
            connection.execute(
                "INSERT INTO draft_sections(process_id,section_type,title,content,sort_order,updated_at) VALUES(?,?,?,?,?,?)",
                (pid, kind, kind, text, index, now()),
            )
    quote = {
        "calculation_bom": [{"description": "Spannmodul", "quantity": 2, "unit": "STK", "unit_price": 120}],
        "solution_plans": [],
    }
    monkeypatch.setattr("app.calculation.selection.calculation_context", lambda *_: deepcopy(quote))
    return database, pid, settings(tmp_path), quote


def test_cache_preserves_manual_sections_and_reuses_llm_for_price_only_changes(example, monkeypatch):
    database, pid, config, quote = example
    calls = []

    def generate(config, data):
        calls.append(deepcopy(data))
        return payload()

    monkeypatch.setattr("app.intelligence.technical.generate_description", generate)
    assert prepare_description(database, config, pid) == payload()
    assert len(calls) == 1 and calls[0]["technical_execution"] == []
    assert prepare_description(database, config, pid) == payload()
    quote["calculation_bom"][0]["unit_price"] = 999
    assert prepare_description(database, config, pid) == payload()
    assert len(calls) == 1
    with database.connect() as connection:
        connection.execute("UPDATE draft_sections SET content='Manuell geänderter Text mit 2 Modulen.' WHERE process_id=? AND section_type='material'", (pid,))
        assert get_description(connection, pid, description_context(connection, pid)) is None
    assert prepare_description(database, config, pid) == payload()
    assert len(calls) == 2
    with database.connect() as connection:
        text = connection.execute("SELECT content FROM draft_sections WHERE process_id=? AND section_type='material'", (pid,)).fetchone()[0]
    assert text == "Manuell geänderter Text mit 2 Modulen."


def test_quantity_change_invalidates_description(example, monkeypatch):
    database, pid, config, quote = example
    monkeypatch.setattr("app.intelligence.technical.generate_description", lambda *_: payload())
    prepare_description(database, config, pid)
    quote["calculation_bom"][0]["quantity"] = 3
    with database.connect() as connection:
        assert get_description(connection, pid, description_context(connection, pid)) is None


def test_prompt_change_invalidates_cached_text_without_changing_inputs(example, monkeypatch):
    database, pid, config, quote = example
    calls = []

    def generate(*_):
        calls.append(True)
        result = payload()
        if len(calls) > 1:
            result["paragraphs"] = ["Die technische Beschreibung folgt dem aktualisierten Schreibauftrag."]
        return result

    monkeypatch.setattr(technical, "generate_description", generate)
    first = prepare_description(database, config, pid)
    assert prepare_description(database, config, pid) == first
    assert len(calls) == 1
    with database.connect() as connection:
        source = description_context(connection, pid)
        assert get_description(connection, pid, source) == first

    original = technical._instructions
    monkeypatch.setattr(technical, "_instructions", lambda language: original(language) + " Neuer Schreibauftrag.")
    with database.connect() as connection:
        assert description_context(connection, pid) == source
        assert get_description(connection, pid, source) is None
    assert len(calls) == 1  # Looking up a stale description never starts generation.
    updated = prepare_description(database, config, pid)
    assert updated != first
    assert prepare_description(database, config, pid) == updated
    assert len(calls) == 2


def test_cache_fallback_is_reused_unless_explicitly_forced(example, monkeypatch):
    database, pid, config, quote = example
    calls = []
    fallback = {"mode": "Regelbasiert", "paragraphs": [], "warning": "Nicht verfügbar."}

    def generate(*_):
        calls.append(True)
        return fallback if len(calls) == 1 else payload()

    monkeypatch.setattr("app.intelligence.technical.generate_description", generate)
    assert prepare_description(database, config, pid) == fallback
    assert prepare_description(database, config, pid) == fallback
    assert len(calls) == 1
    assert prepare_description(database, config, pid, force=True) == payload()
    assert len(calls) == 2


def test_response_is_discarded_if_source_changes_during_llm_call(example, monkeypatch):
    database, pid, config, quote = example

    def generate(*_):
        # A second connection can commit during the model call: no write lock.
        with database.connect() as connection:
            connection.execute("UPDATE draft_sections SET content='Eine neue technische Festlegung.' WHERE process_id=? AND section_type='material'", (pid,))
        return payload()

    monkeypatch.setattr("app.intelligence.technical.generate_description", generate)
    assert prepare_description(database, config, pid) is None
    with database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM technical_descriptions WHERE process_id=?", (pid,)).fetchone()[0] == 0


def test_process_deletion_removes_cached_description(example, monkeypatch):
    database, pid, config, quote = example
    monkeypatch.setattr("app.intelligence.technical.generate_description", lambda *_: payload())
    prepare_description(database, config, pid)
    with database.connect() as connection:
        connection.execute("DELETE FROM offer_processes WHERE id=?", (pid,))
        assert connection.execute("SELECT COUNT(*) FROM technical_descriptions WHERE process_id=?", (pid,)).fetchone()[0] == 0
    assert prepare_description(database, config, pid) is None
