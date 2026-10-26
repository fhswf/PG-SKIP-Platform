"""Purchase handoffs export available order data directly as a single CSV."""

import csv
import io
import json

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.intelligence import AnalysisResult
from app.main import create_app


STAMP = "2026-10-21T10:00:00+00:00"
TEXT = "Bitte bestellen Sie für uns zwei Pneumatiksets PN-001."


@pytest.fixture
def client(tmp_path, monkeypatch):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024 * 1024, "alice", "http://unused", "", "chat-model")
    calls = []

    def analyze(_settings, _customer, _subject, text, _documents, _inventory):
        calls.append(text)
        return (AnalysisResult(
            "Ersatzteil", "normal", "PN-001", "Guten Tag, wir haben Ihren konkreten Bedarf aufgenommen.",
            "LiteLLM + lokales RAG", "", False, summary="Zwei Sätze PN-001 angefordert.",
            internal_note="Materialbedarf für den Einkauf prüfen.", recommended_action="Materialbestellung", inquiry_needed=False,
            material_items=[{"sku": "PN-001", "quantity": 2, "unit": "SATZ", "evidence": "zwei Pneumatiksets PN-001"}],
        ), [], "nicht verfügbar", "PN-001: Bestand 0 SATZ")

    def unexpected_send(*args, **kwargs):
        pytest.fail("Preparing a purchase CSV must not send mail or create a remote order")

    monkeypatch.setattr("app.main.analyze", analyze)
    monkeypatch.setattr("app.main.smtplib.SMTP", unexpected_send)
    app = create_app(settings)
    app.state.analysis_calls = calls
    with TestClient(app) as instance:
        with app.state.database.connect() as connection:
            connection.execute(
                "INSERT INTO inventory_items(owner,sku,description,stock,unit,source_name,updated_at,sap_item_code,supplier_code,warehouse_code,purchase_price,currency,purchase_unit,sales_price,sales_unit) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("alice", "PN-001", "Pneumatikset für zwei Spannmodule", 0, "SATZ", "sap.xlsx", STAMP,
                 "SAP-PN-001", "L-001", "01", "90", "EUR", "SATZ", "108", "SATZ"),
            )
        yield instance


def new_case(client, *, analyzed=True):
    response = client.post("/requests", data={"customer_name": "Demo Kunde", "customer_email": "kunde@example.org",
                           "subject": "Pneumatiksets bestellen", "request_text": TEXT}, follow_redirects=False)
    assert response.status_code == 303
    url = response.headers["location"]
    if analyzed:
        assert client.post(url + "/analyze", follow_redirects=False).status_code == 303
    return url


def select(client, url, **changes):
    return client.post(url + "/processing", data={"category": "Ersatzteil", "priority": "normal",
                       "processing_method": "delegate", "action_type": "Materialbestellung", **changes}, follow_redirects=False)


def state(client):
    with client.app.state.database.connect() as connection:
        return {table: [dict(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY id")]
                for table in ("service_requests", "service_actions", "audit_events", "inventory_items")}


def rows(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"].endswith('.csv"')
    assert response.content.startswith(b"\xef\xbb\xbf") and not response.content.startswith(b"PK")
    return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";"))


@pytest.mark.parametrize("action_type,download", [("Materialbestellung", "material"), ("Vertriebsanfrage", "sales")])
def test_explicit_legacy_document_data_is_preserved_without_the_old_order_module(client, action_type, download):
    url = new_case(client)
    order = {"partner_code": "PARTNER-ALT", "currency": "USD", "reference": "ALT-42",
             "doc_date": "2026-09-01", "due_date": "2026-12-01", "lines": [
                 {"sku": "PN-001", "item_code": "ALT-PN", "description": "Historischer Artikel",
                  "quantity": "3.25", "unit": "SATZ", "unit_price": "42.125", "warehouse_code": "ALT"},
             ]}
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET erp_orders=?", (json.dumps({action_type: order}),))
    assert select(client, url, action_type=action_type).status_code == 303
    exported = rows(client.get(f"{url}/{download}-csv-download"))[0]
    assert (exported["Artikelnummer"], exported["Menge"], exported["Nettopreis"], exported["Währung"]) == ("PN-001", "3.25", "42.125", "USD")
    assert exported["Artikelbezeichnung"] == "Historischer Artikel"
    if action_type == "Materialbestellung":
        assert (exported["Bestellreferenz"], exported["Lieferantennummer"], exported["Lieferdatum"]) == ("ALT-42", "PARTNER-ALT", "2026-12-01")


def test_purchase_selection_immediately_creates_one_csv_with_order_positions_without_an_extra_form(client):
    url = new_case(client)
    selected = select(client, url)
    assert selected.status_code == 303 and selected.headers["location"] == url + "#resolution"
    before = state(client)
    item = before["service_requests"][0]
    assert (item["status"], item["processing_method"], item["selected_action"]) == ("Aktion erstellt", "delegate", "Materialbestellung")
    assert item["resolved_at"] is None
    assert len(before["service_actions"]) == 1
    action = before["service_actions"][0]
    assert action["action_type"] == "Materialbestellung" and action["status"] == "Entwurf"
    exported = rows(client.get(url + "/material-csv-download"))
    assert len(exported) == 1
    assert (exported[0]["Artikelnummer"], exported[0]["Menge"], exported[0]["Einheit"], exported[0]["Nettopreis"]) == ("PN-001", "2", "SATZ", "90")
    assert exported[0]["Währung"] == "EUR"
    assert exported[0]["Artikelbezeichnung"] == "Pneumatikset für zwei Spannmodule"
    assert state(client) == before
    assert len(client.app.state.analysis_calls) == 1


def test_missing_master_data_and_dates_stay_empty_without_blocking_purchase_download(client):
    url = new_case(client, analyzed=False)
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE inventory_items SET sap_item_code='', supplier_code='', warehouse_code='', purchase_price='', currency='', purchase_unit='' WHERE owner='alice'")
    assert client.post(url + "/analyze", follow_redirects=False).status_code == 303
    assert select(client, url).status_code == 303
    before = state(client)
    exported = rows(client.get(url + "/material-csv-download"))[0]
    assert (exported["Artikelnummer"], exported["Menge"], exported["Einheit"]) == ("PN-001", "2", "SATZ")
    assert exported["Nettopreis"] == exported["Währung"] == ""
    assert len(before["service_actions"]) == 1
    assert state(client) == before


def test_stock_quantity_and_sales_price_never_become_purchase_quantity_or_price(client):
    url = new_case(client)
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE inventory_items SET stock=37, purchase_price='' WHERE owner='alice'")
        connection.execute("UPDATE service_requests SET material_items='[]'")
    select(client, url)
    before = state(client)
    exported = rows(client.get(url + "/material-csv-download"))[0]
    assert exported["Artikelnummer"] == "PN-001"
    assert exported["Menge"] == exported["Nettopreis"] == ""
    assert "37" not in (exported["Menge"], exported["Nettopreis"])
    assert state(client) == before


def test_purchase_csv_keeps_multiple_distinct_requested_articles_and_purchase_prices(client):
    url = new_case(client)
    with client.app.state.database.connect() as connection:
        connection.execute(
            "INSERT INTO inventory_items(owner,sku,description,stock,unit,source_name,updated_at,purchase_price,currency,purchase_unit,sales_price,sales_unit) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            ("alice", "DR-001", "Filterdruckregler", 17, "STK", "sap.xlsx", STAMP, "60", "EUR", "STK", "72", "STK"),
        )
        connection.execute("UPDATE service_requests SET material_items=?", (json.dumps([
            {"sku": "PN-001", "quantity": 2, "unit": "SATZ"}, {"sku": "DR-001", "quantity": 1, "unit": "STK"},
        ]),))
    select(client, url)
    before = state(client)
    exported = rows(client.get(url + "/material-csv-download"))
    assert [(row["Artikelnummer"], row["Menge"], row["Nettopreis"]) for row in exported] == [
        ("PN-001", "2", "90"), ("DR-001", "1", "60"),
    ]
    assert state(client) == before


def test_purchase_price_is_blank_when_request_and_price_unit_conflict(client):
    url = new_case(client)
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET material_items=?", (json.dumps([
            {"sku": "PN-001", "quantity": 2, "unit": "STK"},
        ]),))
    select(client, url)
    exported = rows(client.get(url + "/material-csv-download"))[0]
    assert (exported["Menge"], exported["Einheit"], exported["Nettopreis"]) == ("2", "STK", "")


def test_saved_purchase_csv_preserves_its_request_and_price_snapshot_after_changes(client):
    url = new_case(client)
    select(client, url)
    first = state(client)
    action = first["service_actions"][0]
    saved_url = f'{url}/actions/{action["id"]}/csv-download'
    original = client.get(saved_url).content
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE inventory_items SET purchase_price='999', description='Neue Bezeichnung' WHERE owner='alice'")
        connection.execute("UPDATE service_requests SET material_items=?", (json.dumps([
            {"sku": "PN-001", "quantity": 5, "unit": "SATZ"},
        ]),))
    before = state(client)
    assert client.get(saved_url).content == original
    assert rows(client.get(saved_url))[0]["Nettopreis"] == "90"
    assert state(client) == before
    assert select(client, url).status_code == 303
    after = state(client)
    assert len(after["service_actions"]) == 2 and after["service_actions"][0] == action
    current = rows(client.get(url + "/material-csv-download"))[0]
    assert (current["Menge"], current["Nettopreis"]) == ("5", "999")
    assert client.get(saved_url).content == original


def test_restoring_a_previous_purchase_priority_creates_the_correct_latest_snapshot_and_keeps_idempotency(client):
    url = new_case(client)
    select(client, url, priority="normal")
    initial = state(client)
    first_action = initial["service_actions"][0]
    first_url = f'{url}/actions/{first_action["id"]}/csv-download'
    normal_csv = client.get(first_url).content
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET material_items=?", (json.dumps([
            {"sku": "PN-001", "quantity": 3, "unit": "SATZ"},
        ]),))
    select(client, url, priority="hoch")
    urgent = state(client)
    second_action = urgent["service_actions"][-1]
    second_url = f'{url}/actions/{second_action["id"]}/csv-download'
    urgent_csv = client.get(second_url).content
    assert rows(client.get(url + "/material-csv-download"))[0]["Menge"] == "3"
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET material_items=?", (json.dumps([
            {"sku": "PN-001", "quantity": 2, "unit": "SATZ"},
        ]),))
    select(client, url, priority="normal")
    restored = state(client)
    assert len(restored["service_actions"]) == 3
    assert restored["service_actions"][:2] == urgent["service_actions"]
    assert rows(client.get(url + "/material-csv-download"))[0]["Menge"] == "2"
    assert json.loads(restored["service_actions"][-1]["payload"])["priority"] == "normal"
    assert client.get(url + "/material-csv-download").content == normal_csv
    assert client.get(first_url).content == normal_csv and client.get(second_url).content == urgent_csv
    assert state(client) == restored
    select(client, url, priority="normal")
    assert state(client)["service_actions"] == restored["service_actions"]
    assert state(client)["audit_events"] == restored["audit_events"]
    assert len(client.app.state.analysis_calls) == 1


@pytest.mark.parametrize("suffix", ["/erp-order", "/erp-order/download"])
def test_previous_erp_form_urls_only_redirect_to_the_read_only_csv(client, suffix):
    url = new_case(client)
    select(client, url)
    before = state(client)
    response = client.get(url + suffix, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == url + "/material-csv-download"
    assert rows(client.get(response.headers["location"]))
    assert state(client) == before


def test_stale_previous_erp_form_cannot_write_or_create_an_order(client):
    url = new_case(client)
    select(client, url)
    before = state(client)
    response = client.post(url + "/erp-order", data={"partner_code": "L-001", "due_date": "2026-11-20", "quantity": ["200"]}, follow_redirects=False)
    assert response.status_code == 405
    assert state(client) == before


@pytest.mark.parametrize("suffix", ["sap-download", "download"])
def test_old_material_sap_and_text_downloads_redirect_to_the_saved_csv(client, suffix):
    url = new_case(client)
    select(client, url)
    action = state(client)["service_actions"][0]
    before = state(client)
    response = client.get(f'{url}/actions/{action["id"]}/{suffix}', follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == f'{url}/actions/{action["id"]}/csv-download'
    assert rows(client.get(response.headers["location"]))
    assert state(client) == before


def test_historical_sap_purchase_snapshot_remains_downloadable_as_order_csv(client):
    url = new_case(client)
    request_id = int(url.rsplit("/", 1)[-1])
    payload = {"customer": "Historischer Kunde", "recipient": "alt@example.org", "request_subject": "Alter Materialbedarf",
               "category": "Ersatzteil", "priority": "normal", "purchase_order": {
                   "currency": "EUR", "vendor_code": "L-ALT", "doc_date": "2026-10-20", "due_date": "2026-11-20",
                   "lines": [{"sku": "PN-001", "item_code": "SAP-PN-001", "description": "Historisches Set", "quantity": "3",
                              "unit": "SATZ", "unit_price": "95.50", "warehouse_code": "01"}],
               }}
    with client.app.state.database.connect() as connection:
        action_id = connection.execute(
            "INSERT INTO service_actions(service_request_id,action_type,status,payload,created_at) VALUES (?,?,?,?,?)",
            (request_id, "Materialbestellung", "Entwurf", json.dumps(payload), STAMP),
        ).lastrowid
    before = state(client)
    response = client.get(f'{url}/actions/{action_id}/sap-download', follow_redirects=False)
    assert response.status_code == 303
    exported = rows(client.get(response.headers["location"]))[0]
    assert (exported["Menge"], exported["Nettopreis"], exported["Artikelbezeichnung"]) == ("3", "95.5", "Historisches Set")
    assert state(client) == before


def test_purchase_csv_is_owner_scoped_and_requires_explicit_selection(client):
    url = new_case(client, analyzed=False)
    before = state(client)
    assert client.get(url + "/material-csv-download").status_code == 409
    assert client.get(url + "/erp-order").status_code == 409
    assert client.get(url + "/material-csv-download", headers={"X-User": "bob"}).status_code == 404
    assert client.get("/requests/999999/material-csv-download").status_code == 404
    assert state(client) == before
    assert client.post(url + "/analyze", follow_redirects=False).status_code == 303
    select(client, url)
    action = state(client)["service_actions"][0]
    before = state(client)
    for suffix in ("/material-csv-download", "/erp-order", "/erp-order/download", f'/actions/{action["id"]}/csv-download'):
        assert client.get(url + suffix, headers={"X-User": "bob"}).status_code == 404
    assert state(client) == before


def test_purchase_export_is_unavailable_before_analysis_and_cannot_be_selected_after_completion(client):
    url = new_case(client, analyzed=False)
    before = state(client)
    assert select(client, url).status_code == 409
    assert client.get(url + "/material-csv-download").status_code == 409
    assert state(client) == before
    client.post(url + "/analyze")
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET processing_method='delegate', selected_action='Materialbestellung', status='Gelöst'")
    before = state(client)
    assert select(client, url).status_code == 409
    assert client.get(url + "/material-csv-download").status_code == 409
    assert state(client) == before
