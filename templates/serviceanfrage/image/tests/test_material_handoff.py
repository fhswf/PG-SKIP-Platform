"""Material handoffs prepare a single order CSV without an extra data form."""

import csv
import io
import json

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.intelligence import AnalysisResult
from app.main import create_app


ORIGINAL = "Bitte ein Pneumatikset PN-001 bestellen, Menge 1 Satz."
STAMP = "2026-10-21T10:00:00+00:00"


@pytest.fixture
def client(tmp_path, monkeypatch):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024 * 1024, "alice", "http://unused", "", "chat-model")
    calls = []

    def analyze(_settings, _customer, _subject, text, _documents, _inventory):
        calls.append(text)
        return (AnalysisResult("Ersatzteil", "normal", "PN-001", "", "LiteLLM + lokales RAG", "", False,
                               summary="Pneumatikset als Reserve angefragt.", internal_note="",
                               recommended_action="Materialbestellung", inquiry_needed=False,
                               material_items=[{"sku": "PN-001", "quantity": 1, "unit": "SATZ", "evidence": "Menge 1 Satz"}]),
                [], "nicht verfügbar", "PN-001 ist derzeit nicht auf Lager.")

    def unexpected_send(*args, **kwargs):
        pytest.fail("Preparing a material export must not send mail or trigger procurement")

    monkeypatch.setattr("app.main.analyze", analyze)
    monkeypatch.setattr("app.main.smtplib.SMTP", unexpected_send)
    app = create_app(settings)
    app.state.analysis_calls = calls
    with TestClient(app) as test_client:
        with app.state.database.connect() as connection:
            connection.execute("INSERT INTO inventory_items(owner, sku, description, stock, unit, source_name, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                               ("alice", "PN-001", "Pneumatikset für zwei Spannmodule", 0, "SATZ", "bestand.xlsx", STAMP))
        yield test_client


def new_request(client, *, analyzed=True):
    response = client.post("/requests", data={"customer_name": "Demo Gehäusetechnik", "customer_email": "kunde@example.org",
                           "subject": "Pneumatikset als Reserve", "request_text": ORIGINAL}, follow_redirects=False)
    assert response.status_code == 303
    url = response.headers["location"]
    if analyzed:
        assert client.post(url + "/analyze", follow_redirects=False).status_code == 303
    return url


def choose(client, url, **changes):
    data = {"processing_method": "delegate", "category": "Ersatzteil", "priority": "normal", "action_type": "Materialbestellung", **changes}
    return client.post(url + "/processing", data=data, follow_redirects=False)


def snapshot(client):
    with client.app.state.database.connect() as connection:
        return {table: [dict(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY id")]
                for table in ("service_requests", "service_actions", "audit_events", "inventory_items")}


def rows(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";"))


def test_material_choice_without_sap_master_data_immediately_prepares_available_order_values(client):
    url = new_request(client)
    chosen = choose(client, url)
    assert chosen.status_code == 303
    assert chosen.headers["location"] == url + "#resolution"
    after = snapshot(client)
    item = after["service_requests"][0]
    assert item["processing_method"] == "delegate" and item["selected_action"] == "Materialbestellung"
    assert item["status"] == "Aktion erstellt"
    assert item["resolved_at"] is None
    assert item["response_text"] == ""
    assert len(after["service_actions"]) == 1
    assert after["service_actions"][0]["action_type"] == "Materialbestellung"
    assert after["service_actions"][0]["status"] == "Entwurf"
    assert len(client.app.state.analysis_calls) == 1
    exported = rows(client.get(url + "/material-csv-download"))[0]
    assert (exported["Artikelnummer"], exported["Menge"], exported["Einheit"]) == ("PN-001", "1", "SATZ")
    assert exported["Lieferantennummer"] == exported["Lieferdatum"] == exported["SAP-Artikelnummer"] == exported["Nettopreis"] == ""
    page = client.get(url)
    assert page.context["csv_handoff"] is True
    response = client.get(url + "/erp-order/download", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == url + "/material-csv-download"
    assert snapshot(client) == after


def test_part_reference_alone_does_not_become_a_quantity_of_one(client):
    url = new_request(client)
    request_id = int(url.rsplit("/", 1)[-1])
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET material_items='[]' WHERE id=?", (request_id,))
    assert choose(client, url).status_code == 303
    exported = rows(client.get(url + "/material-csv-download"))[0]
    assert exported["Menge"] == ""
    assert len(snapshot(client)["service_actions"]) == 2


def test_another_selected_method_does_not_expose_a_material_csv(client):
    url = new_request(client)
    assert choose(client, url, processing_method="inquire").status_code == 303
    before = snapshot(client)
    page = client.get(url)
    assert before["service_requests"][0]["recommended_action"] == "Materialbestellung"
    assert page.context["selected_forwarding_type"] == "Materialbestellung"
    assert page.context["csv_handoff"] is False
    assert client.get(url + "/erp-order/download").status_code == 409
    assert snapshot(client) == before


def test_legacy_selected_material_without_a_snapshot_has_a_read_only_csv(client):
    url = new_request(client)
    request_id = int(url.rsplit("/", 1)[-1])
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET processing_method='', selected_action='Materialbestellung', status='Aktion erstellt' WHERE id=?", (request_id,))
        connection.execute("DELETE FROM service_actions WHERE service_request_id=?", (request_id,))
    before = snapshot(client)
    page = client.get(url)
    assert page.context["csv_handoff"] is True
    response = client.get(url + "/erp-order/download", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == url + "/material-csv-download"
    assert rows(client.get(response.headers["location"]))[0]["Menge"] == "1"
    assert snapshot(client) == before


def test_material_selection_and_legacy_downloads_are_owner_scoped(client):
    url = new_request(client)
    before = snapshot(client)
    data = {"processing_method": "delegate", "category": "Ersatzteil", "priority": "normal", "action_type": "Materialbestellung"}
    assert client.post(url + "/processing", data=data, headers={"X-User": "bob"}).status_code == 404
    assert client.get(url + "/erp-order", headers={"X-User": "bob"}).status_code == 404
    assert client.get(url + "/erp-order/download", headers={"X-User": "bob"}).status_code == 404
    assert client.get("/requests/999999/erp-order/download").status_code == 404
    assert snapshot(client) == before


def test_material_export_cannot_be_prepared_before_analysis_or_after_completion(client):
    url = new_request(client, analyzed=False)
    before = snapshot(client)
    assert choose(client, url).status_code == 409
    assert client.get(url + "/erp-order/download").status_code == 409
    assert snapshot(client) == before
    assert not client.app.state.analysis_calls
    assert client.post(url + "/analyze", follow_redirects=False).status_code == 303
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET status='Gelöst', processing_method='delegate', selected_action='Materialbestellung'")
    before = snapshot(client)
    assert choose(client, url).status_code == 409
    assert client.get(url + "/erp-order/download").status_code == 409
    assert snapshot(client) == before


@pytest.mark.parametrize("changes", ({"processing_method": "inquire"}, {"processing_method": "complete"},
                                     {"action_type": "Support-Ticket"}, {"action_type": "Wartungsauftrag"}))
def test_non_erp_processing_choices_do_not_create_purchase_exports(client, changes):
    url = new_request(client)
    earlier = snapshot(client)
    assert choose(client, url, **changes).status_code == 303
    before = snapshot(client)
    assert before["service_actions"] == earlier["service_actions"]
    assert client.get(url).context["csv_handoff"] is False
    assert client.get(url + "/erp-order/download").status_code == 409
    assert snapshot(client) == before
