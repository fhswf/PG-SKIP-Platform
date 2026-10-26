"""The model may explain the ledger, but cannot replace its figures or steps."""
from copy import deepcopy
from dataclasses import replace
from decimal import Decimal
from io import BytesIO
import json
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest

from app.config import Settings
from app.intelligence.explanation import generate_explanation
from app.calculation.structured import calculate_structured_quote
from app.catalog.imports import parse_workbook


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path, tmp_path / "test.db", 1024, "test@example.org",
                    "http://litellm", "private-api-key", "chat-model")


@pytest.fixture
def calculation():
    root = Path(__file__).parents[2] / "testdata/Beispiel 1/Intern"
    datasets = {kind: parse_workbook((root / name).read_bytes(), name) for kind, name in (
        ("MATERIAL", "Materialliste_Sondermaschinenbau.xlsx"),
        ("KALKULATION", "Interne_Kalkulationssaetze.xlsx"),
    )}
    return calculate_structured_quote(datasets, [{"baugruppe_id": "BG-SPANN-001", "menge": "1"}],
                                      "STANDARD", "2026-10-14")


def response_payload():
    return {
        "summary": "Der Preis entsteht aus Material, Arbeitsaufwand und den festgelegten Zuschlägen.",
        "steps": [
            {"id": "material", "text": "Die Stückliste legt den Materialbedarf fest. Die zugeordneten Artikelpreise bestimmen dessen Kosten."},
            {"id": "labor", "text": "Für Konstruktion, Montage und Prüfung werden die hinterlegten Arbeitsstunden und Stundensätze verwendet."},
            {"id": "rule_0", "text": "Die Materialgemeinkosten werden auf die direkten Materialkosten aufgeschlagen."},
            {"id": "rule_1", "text": "Der Verkaufsaufschlag bezieht sich auf die Gesamtkosten einschließlich der Materialgemeinkosten."},
            {"id": "final", "text": "Die direkten Kosten und alle Zuschläge ergeben den Nettopreis des Angebots."},
        ],
    }


def mock_model(monkeypatch, payload, seen=None):
    encoded = json.dumps({"choices": [{"message": {"content": payload}}]}).encode()

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, limit=-1):
            return encoded[:limit] if limit >= 0 else encoded

    def open_request(http_request, timeout):
        if seen is not None:
            seen.append((http_request, timeout))
        return FakeResponse()

    monkeypatch.setattr('app.intelligence.explanation.request.urlopen', open_request)


def test_example_one_fallback_keeps_exact_engine_formulas(settings, calculation):
    result = generate_explanation(replace(settings, litellm_enabled=False), calculation)
    assert result["mode"] == "Regelbasiert"
    steps = {step["id"]: step for step in result["steps"]}
    assert steps["material"]["formula"] == "150,00 + 240,00 + 90,00 + 60,00 + 40,00 = 580,00 EUR"
    assert steps["labor"]["formula"] == "300,00 + 360,00 + 160,00 = 820,00 EUR"
    assert steps["rule_0"]["formula"] == "10 % × 580,00 EUR = 58,00 EUR"
    assert steps["rule_1"]["formula"] == "20 % × 1.458,00 EUR = 291,60 EUR"
    assert steps["final"]["formula"] == "1.400,00 + 58,00 + 291,60 = 1.749,60 EUR"
    assert "Kostenaufschlag" not in result["warning"]
    json.dumps(result)


def test_llm_explains_every_known_step_and_never_owns_figures(settings, calculation, monkeypatch):
    seen = []
    mock_model(monkeypatch, json.dumps(response_payload()), seen)
    original = deepcopy(calculation)
    result = generate_explanation(settings, calculation, {"secret": "do-not-send"})
    assert result["mode"] == "LiteLLM" and result["warning"] is None
    assert result["steps"][2]["text"] == response_payload()["steps"][2]["text"]
    assert result["steps"][-1]["formula"].endswith("1.749,60 EUR")
    assert calculation == original
    http_request, timeout = seen[0]
    assert timeout <= 45
    assert http_request.full_url == "http://litellm/v1/chat/completions"
    assert http_request.get_header("Authorization") == "Bearer private-api-key"
    assert b"private-api-key" not in http_request.data
    assert b"do-not-send" not in http_request.data
    assert b"source_cells" not in http_request.data
    assert b"Kundenanfrage" not in http_request.data
    payload = json.loads(http_request.data)
    assert payload["temperature"] <= 0.2
    assert payload["model"] == "chat-model"
    assert "1.749,60" in payload["messages"][1]["content"]


def test_reordered_model_steps_are_restored_to_ledger_order(settings, calculation, monkeypatch):
    payload = response_payload()
    payload["steps"].reverse()
    mock_model(monkeypatch, "```json\n" + json.dumps(payload) + "\n```")
    result = generate_explanation(settings, calculation)
    assert result["mode"] == "LiteLLM"
    assert [step["id"] for step in result["steps"]] == ["material", "labor", "rule_0", "rule_1", "final"]


@pytest.mark.parametrize("mutation", [
    lambda p: p["steps"].pop(),
    lambda p: p["steps"].append(p["steps"][0]),
    lambda p: p["steps"][0].update(id="invented"),
    lambda p: p["steps"][1].update(id="material"),
    lambda p: p["steps"][0].update(text="Das Material kostet 9999 Euro."),
    lambda p: p["steps"][0].update(text="Das Material kostet ９９９ Euro."),
    lambda p: p["steps"][0].update(text="Das Material kostet hundert EUR."),
    lambda p: p["steps"][0].update(text="Das Material kostet zehntausend Euro."),
    lambda p: p["steps"][0].update(text="Die Montage erfordert acht Stunden."),
    lambda p: p["steps"][0].update(text="Der Zuschlag wird als % berechnet."),
    lambda p: p["steps"][0].update(formula="9999"),
    lambda p: p["steps"][0].update(text="kurz"),
    lambda p: p["steps"][0].update(text="A" * 701),
    lambda p: p.update(summary="Der Preis beträgt 9999 Euro."),
    lambda p: p.update(sales_price="9999"),
])
def test_untrusted_reply_cannot_add_figures_or_change_ledger(mutation, settings, calculation, monkeypatch):
    payload = response_payload()
    mutation(payload)
    mock_model(monkeypatch, json.dumps(payload))
    result = generate_explanation(settings, calculation)
    assert result["mode"] == "Regelbasiert" and result["warning"]
    assert result["steps"][-1]["formula"].endswith("1.749,60 EUR")
    assert "9999" not in json.dumps(result)


@pytest.mark.parametrize("content", ["not json", "[]", '{"summary":null,"steps":[]}', None])
def test_malformed_model_response_falls_back(settings, calculation, monkeypatch, content):
    mock_model(monkeypatch, content)
    result = generate_explanation(settings, calculation)
    assert result["mode"] == "Regelbasiert"
    assert result["warning"]


@pytest.mark.parametrize("failure", [
    URLError("unavailable"), TimeoutError("timeout"),
    HTTPError("http://litellm", 500, "error", {}, BytesIO(b"private-api-key")),
])
def test_unavailable_model_preserves_readable_quote_and_hides_error_body(settings, calculation, monkeypatch, failure):
    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr('app.intelligence.explanation.request.urlopen', fail)
    result = generate_explanation(settings, calculation)
    assert result["mode"] == "Regelbasiert" and result["steps"]
    assert "private-api-key" not in json.dumps(result)
    assert calculation["sales_price"] == Decimal("1749.60")


@pytest.mark.parametrize("variant", ["disabled", "missing_key", "open_quote"])
def test_no_network_for_disabled_unconfigured_or_open_quote(variant, settings, calculation, monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("No network request expected")

    monkeypatch.setattr('app.intelligence.explanation.request.urlopen', fail)
    if variant == "disabled":
        settings = replace(settings, litellm_enabled=False)
    elif variant == "missing_key":
        settings = replace(settings, litellm_api_key="")
    else:
        calculation.update(complete=False, sales_price=None, calculated_price=Decimal("1749.60"))
    result = generate_explanation(settings, calculation)
    assert result["mode"] == "Regelbasiert" and result["warning"]
    if variant == "open_quote":
        assert result["steps"][-1]["formula"] == "Noch offen"
        assert "1.749,60" not in json.dumps(result)


def test_discounts_fractional_rates_and_additional_costs_stay_explicit(settings, calculation):
    calculation["other_cost"] = Decimal("25.00")
    calculation["rules"] = [{
        "description": "Nachlass", "direction": "ABSCHLAG", "basis_code": "ANGEBOT_ZWISCHENSUMME",
        "rate": Decimal("0.0125"), "basis": Decimal("100"), "amount": Decimal("-1.25"),
    }]
    calculation["direct_cost"] = Decimal("100")
    calculation["sales_price"] = Decimal("98.75")
    result = generate_explanation(replace(settings, litellm_enabled=False), calculation)
    steps = {step["id"]: step for step in result["steps"]}
    assert steps["other"]["formula"] == "25,00 EUR"
    assert steps["rule_0"]["formula"] == "1,25 % × 100,00 EUR = 1,25 EUR"
    assert "Abschlag" in steps["rule_0"]["text"]
    assert steps["final"]["formula"] == "100,00 − 1,25 = 98,75 EUR"
