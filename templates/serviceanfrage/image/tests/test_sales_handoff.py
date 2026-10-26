import csv
import io
import json

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.intelligence import AnalysisResult
from app.main import create_app


STAMP = "2026-10-21T10:00:00+00:00"
ORIGINAL = "Bitte ein Angebot für zwei Pneumatiksets PN-001. Keine Bestellung auslösen."


@pytest.fixture
def client(tmp_path, monkeypatch):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024 * 1024, "alice", "http://unused", "", "chat-model")
    calls = []

    def analyze(_settings, _customer, _subject, text, _documents, _inventory):
        calls.append(text)
        return (AnalysisResult("Ersatzteil", "normal", "PN-001", "Guten Tag, wir haben Ihre Angebotsanfrage aufgenommen.",
                               "LiteLLM + lokales RAG", "", False, summary="Zwei Pneumatiksets angefragt.",
                               internal_note="Angebot für den Kunden prüfen.", recommended_action="Vertriebsanfrage", inquiry_needed=False,
                               material_items=[{"sku": "PN-001", "quantity": 2, "unit": "SATZ", "evidence": "zwei Pneumatiksets PN-001"}]),
                [], "nicht verfügbar", "PN-001: Bestand 0 SATZ")

    def unexpected_send(*args, **kwargs):
        pytest.fail("Preparing a sales CSV must not send mail or create an ERP order")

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
    result = client.post("/requests", data={"customer_name": "Demo Gehäusetechnik", "customer_email": "kunde@example.org",
                         "subject": "Angebot Pneumatiksets", "request_text": ORIGINAL}, follow_redirects=False)
    assert result.status_code == 303
    url = result.headers["location"]
    if analyzed:
        assert client.post(url + "/analyze", follow_redirects=False).status_code == 303
    return url


def choose(client, url, **changes):
    return client.post(url + "/processing", data={"processing_method": "delegate", "category": "Ersatzteil", "priority": "normal",
                       "action_type": "Vertriebsanfrage", **changes}, follow_redirects=False)


@pytest.fixture
def legacy_sales_case(client):
    """Represent a migrated selected request that predates automatic snapshots."""
    url = new_case(client)
    request_id = int(url.rsplit("/", 1)[-1])
    with client.app.state.database.connect() as connection:
        connection.execute("DELETE FROM service_actions WHERE service_request_id=?", (request_id,))
        connection.execute("UPDATE service_requests SET processing_method='', selected_action='Vertriebsanfrage', status='Aktion erstellt' WHERE id=?", (request_id,))
    return url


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


def test_sales_selection_immediately_prepares_one_csv_without_erp_completion_or_customer_text_review(client):
    url = new_case(client)
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE inventory_items SET sap_item_code='', supplier_code='', warehouse_code=''")
    selected = choose(client, url)
    assert selected.status_code == 303 and selected.headers["location"] == url + "#resolution"
    after = state(client)
    item = after["service_requests"][0]
    assert item["status"] == "Aktion erstellt" and item["resolved_at"] is None
    assert item["processing_method"] == "delegate" and item["selected_action"] == "Vertriebsanfrage"
    assert len(after["service_actions"]) == 2
    action = after["service_actions"][-1]
    assert action["action_type"] == "Vertriebsanfrage" and action["status"] == "Entwurf"
    exported = rows(client.get(url + "/sales-csv-download"))
    assert len(exported) == 1
    assert exported[0]["Kunde"] == "Demo Gehäusetechnik"
    assert exported[0]["Artikelnummer"] == "PN-001" and exported[0]["Menge"] == "2"
    assert exported[0]["Einheit"] == "SATZ"
    assert exported[0]["Nettopreis"] == "108" and exported[0]["Währung"] == "EUR"
    assert exported[0]["Artikelbezeichnung"] == "Pneumatikset für zwei Spannmodule"
    assert state(client) == after
    assert len(client.app.state.analysis_calls) == 1


def test_missing_quantities_and_sales_prices_stay_blank_without_blocking_download(client):
    url = new_case(client)
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE inventory_items SET stock=37, sales_price='', sales_unit='', currency='' WHERE owner='alice'")
        connection.execute("UPDATE service_requests SET material_items='[]'")
    assert choose(client, url).status_code == 303
    before = state(client)
    exported = rows(client.get(url + "/sales-csv-download"))[0]
    assert exported["Artikelnummer"] == "PN-001"
    assert exported["Menge"] == "" and exported["Nettopreis"] == "" and exported["Währung"] == ""
    assert "37" not in (exported["Menge"], exported["Nettopreis"])
    assert "90" != exported["Nettopreis"]
    assert len(before["service_actions"]) == 2
    assert state(client) == before


def test_an_article_unknown_to_inventory_can_still_be_forwarded_without_invented_values(client):
    url = new_case(client)
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET spare_part_ref='X-UNKNOWN', material_items=?", (json.dumps([
            {"sku": "X-UNKNOWN", "quantity": 3, "unit": "STK", "evidence": "3 Stück"},
        ]),))
    assert choose(client, url).status_code == 303
    before = state(client)
    exported = rows(client.get(url + "/sales-csv-download"))[0]
    assert (exported["Artikelnummer"], exported["Menge"], exported["Einheit"]) == ("X-UNKNOWN", "3", "STK")
    assert exported["Nettopreis"] == exported["Artikelbezeichnung"] == ""
    assert state(client) == before


def test_multiple_requested_articles_produce_one_row_each_with_sales_prices_only(client):
    url = new_case(client)
    with client.app.state.database.connect() as connection:
        connection.execute(
            "INSERT INTO inventory_items(owner,sku,description,stock,unit,source_name,updated_at,purchase_price,currency,purchase_unit,sales_price,sales_unit) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            ("alice", "DR-001", "Filterdruckregler", 17, "STK", "stock.xlsx", STAMP, "60", "EUR", "STK", "72", "STK"),
        )
        connection.execute("UPDATE service_requests SET material_items=?", (json.dumps([
            {"sku": "PN-001", "quantity": 2, "unit": "SATZ"},
            {"sku": "DR-001", "quantity": 1, "unit": "STK"},
        ]),))
    assert choose(client, url).status_code == 303
    before = state(client)
    exported = rows(client.get(url + "/sales-csv-download"))
    assert [(row["Artikelnummer"], row["Menge"], row["Nettopreis"]) for row in exported] == [
        ("PN-001", "2", "108"), ("DR-001", "1", "72"),
    ]
    assert state(client) == before


def test_identical_selection_reuses_the_snapshot_and_repeated_downloads_never_mutate_it(client):
    url = new_case(client)
    choose(client, url)
    before = state(client)
    action = before["service_actions"][0]
    saved_url = f'{url}/actions/{action["id"]}/csv-download'
    original = client.get(saved_url).content
    for _ in range(2):
        assert choose(client, url).status_code == 303
        assert client.get(url + "/sales-csv-download").content == original
        assert client.get(saved_url).content == original
    after = state(client)
    assert after["service_actions"] == before["service_actions"]
    assert after["audit_events"] == before["audit_events"]
    assert len(client.app.state.analysis_calls) == 1


def test_restoring_a_previous_sales_priority_creates_a_current_snapshot_instead_of_serving_the_latest_different_one(client):
    url = new_case(client)
    assert choose(client, url, priority="normal").status_code == 303
    initial = state(client)
    initial_action = initial["service_actions"][0]
    initial_url = f'{url}/actions/{initial_action["id"]}/csv-download'
    initial_csv = client.get(initial_url).content

    assert choose(client, url, priority="hoch").status_code == 303
    urgent = state(client)
    assert len(urgent["service_actions"]) == 2
    urgent_action = urgent["service_actions"][-1]
    urgent_url = f'{url}/actions/{urgent_action["id"]}/csv-download'
    urgent_csv = client.get(urgent_url).content
    assert rows(client.get(url + "/sales-csv-download"))[0]["Priorität"] == "hoch"

    assert choose(client, url, priority="normal").status_code == 303
    restored = state(client)
    assert len(restored["service_actions"]) == 3
    assert restored["service_actions"][:2] == urgent["service_actions"]
    assert restored["service_actions"][-1]["id"] > urgent_action["id"]
    assert rows(client.get(url + "/sales-csv-download"))[0]["Priorität"] == "normal"
    assert client.get(url + "/sales-csv-download").content == initial_csv
    assert client.get(initial_url).content == initial_csv
    assert client.get(urgent_url).content == urgent_csv
    assert state(client) == restored
    assert choose(client, url, priority="normal").status_code == 303
    assert state(client)["service_actions"] == restored["service_actions"]
    assert state(client)["audit_events"] == restored["audit_events"]
    assert len(client.app.state.analysis_calls) == 1


def test_saved_sales_download_preserves_original_request_and_master_values_after_edits(client):
    url = new_case(client)
    choose(client, url)
    action = state(client)["service_actions"][0]
    saved_url = f'{url}/actions/{action["id"]}/csv-download'
    original = client.get(saved_url).content
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE inventory_items SET sales_price='999', description='Geänderte Bezeichnung' WHERE owner='alice'")
        connection.execute("UPDATE service_requests SET customer_name='Geänderter Kunde', material_items=?", (json.dumps([
            {"sku": "PN-001", "quantity": 5, "unit": "SATZ"},
        ]),))
    before = state(client)
    assert client.get(saved_url).content == original
    old_row = rows(client.get(saved_url))[0]
    assert (old_row["Kunde"], old_row["Menge"], old_row["Nettopreis"]) == ("Demo Gehäusetechnik", "2", "108")
    assert state(client) == before
    assert choose(client, url).status_code == 303
    current = state(client)
    assert len(current["service_actions"]) == 2
    assert current["service_actions"][0] == action
    new_row = rows(client.get(url + "/sales-csv-download"))[0]
    assert (new_row["Kunde"], new_row["Menge"], new_row["Nettopreis"]) == ("Geänderter Kunde", "5", "999")
    assert client.get(saved_url).content == original


def test_analysis_automatically_selects_the_model_sales_method_and_prepares_a_local_csv_draft(client):
    url = new_case(client)
    before = state(client)
    item = before["service_requests"][0]
    assert item["processing_method"] == "delegate"
    assert item["selected_action"] == "Vertriebsanfrage"
    assert len(before["service_actions"]) == 1
    assert before["service_actions"][0]["status"] == "Entwurf"
    assert rows(client.get(url + "/sales-csv-download"))[0]["Menge"] == "2"
    assert state(client) == before


def test_sales_selection_and_downloads_are_owner_scoped(client):
    url = new_case(client)
    before = state(client)
    assert client.get(url + "/sales-csv-download", headers={"X-User": "bob"}).status_code == 404
    assert client.get("/requests/999999/sales-csv-download").status_code == 404
    assert state(client) == before
    choose(client, url)
    action = state(client)["service_actions"][0]
    for suffix in ("/sales-csv-download", f'/actions/{action["id"]}/csv-download', "/erp-order", "/erp-order/download"):
        assert client.get(url + suffix, headers={"X-User": "bob"}).status_code == 404


@pytest.mark.parametrize("suffix", ["/erp-order", "/erp-order/download"])
def test_legacy_sales_data_forms_redirect_to_single_csv_without_any_writes(client, suffix):
    url = new_case(client)
    choose(client, url)
    before = state(client)
    response = client.get(url + suffix, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == url + "/sales-csv-download"
    assert rows(client.get(response.headers["location"]))
    assert state(client) == before


@pytest.mark.parametrize("suffix", ["sap-download", "download"])
def test_saved_sales_legacy_sap_and_text_links_redirect_to_the_saved_csv(client, suffix):
    url = new_case(client)
    choose(client, url)
    action = state(client)["service_actions"][0]
    before = state(client)
    response = client.get(f'{url}/actions/{action["id"]}/{suffix}', follow_redirects=False)
    assert response.status_code == 303
    expected = f'{url}/actions/{action["id"]}/csv-download'
    assert response.headers["location"] == expected
    assert rows(client.get(expected))
    assert state(client) == before


def test_legacy_selected_sales_case_without_a_saved_snapshot_still_has_a_read_only_csv(client, legacy_sales_case):
    url = legacy_sales_case
    before = state(client)
    assert not before["service_actions"]
    assert rows(client.get(url + "/sales-csv-download"))[0]["Menge"] == "2"
    assert state(client) == before


def test_historical_sales_sap_snapshot_downloads_as_csv_using_its_saved_values(client):
    url = new_case(client)
    request_id = int(url.rsplit("/", 1)[-1])
    old_payload = {"customer": "Historischer Kunde", "recipient": "historisch@example.org", "request_subject": "Frühere Vertriebsanfrage",
                   "category": "Ersatzteil", "priority": "normal", "sales_order": {
                       "currency": "EUR", "lines": [{"sku": "PN-001", "item_code": "SAP-PN-001", "description": "Historisches Set",
                                                        "quantity": "3", "unit": "SATZ", "unit_price": "149.50", "warehouse_code": "01"}],
                   }}
    with client.app.state.database.connect() as connection:
        action_id = connection.execute(
            "INSERT INTO service_actions(service_request_id,action_type,status,payload,created_at) VALUES (?,?,?,?,?)",
            (request_id, "Vertriebsanfrage", "Entwurf", json.dumps(old_payload), STAMP),
        ).lastrowid
    before = state(client)
    response = client.get(f'{url}/actions/{action_id}/sap-download', follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == f'{url}/actions/{action_id}/csv-download'
    exported = rows(client.get(response.headers["location"]))[0]
    assert (exported["Kunde"], exported["Menge"], exported["Nettopreis"]) == ("Historischer Kunde", "3", "149.5")
    assert state(client) == before


def test_sales_price_is_left_blank_when_request_and_catalog_units_conflict(client):
    url = new_case(client)
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET material_items=?", (json.dumps([
            {"sku": "PN-001", "quantity": 2, "unit": "STK"},
        ]),))
    choose(client, url)
    exported = rows(client.get(url + "/sales-csv-download"))[0]
    assert exported["Menge"] == "2" and exported["Einheit"] == "STK"
    assert exported["Nettopreis"] == ""


def test_sales_handoff_cannot_be_selected_before_analysis_or_after_completion(client):
    url = new_case(client, analyzed=False)
    before = state(client)
    assert choose(client, url).status_code == 409
    assert client.get(url + "/sales-csv-download").status_code == 409
    assert state(client) == before
    client.post(url + "/analyze")
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET processing_method='delegate', selected_action='Vertriebsanfrage', status='Gelöst'")
    before = state(client)
    assert choose(client, url).status_code == 409
    assert client.get(url + "/sales-csv-download").status_code == 409
    assert state(client) == before


@pytest.mark.parametrize("method", ["inquire", "complete"])
def test_other_processing_method_with_sales_target_does_not_create_a_csv_action(client, method):
    url = new_case(client)
    initial = state(client)
    assert choose(client, url, processing_method=method).status_code == 303
    before = state(client)
    assert len(before["service_actions"]) == 1
    assert before["service_actions"] == initial["service_actions"]
    assert client.get(url + "/sales-csv-download").status_code == 409
    assert state(client) == before
