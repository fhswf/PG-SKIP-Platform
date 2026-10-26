import csv
import io
import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.erp_export import CSV_ACTIONS, build_csv_export
from app.main import create_app


def snapshot(action_type="Wartungsauftrag"):
    action = {"id": 17, "service_request_id": 8, "action_type": action_type,
              "created_at": "2026-10-20T10:00:00+00:00"}
    payload = {"customer": 'Müller; "Anlagenbau"', "recipient": "kunde@example.org",
               "request_subject": "Pneumatikset PN-001", "category": "Ersatzteil", "priority": "normal",
               "spare_part_ref": "PN-001", "inventory_status": "nicht verfügbar",
               "inventory_detail": "Kein Lagerbestand; Liefertermin unbekannt.",
               "internal_note": 'Anliegen: Ersatzteil anfragen.\nBekannt: "PN-001"; noch keine Bestellung.',
               "body": "Veralteter interner Text", "customer_response": "Separate Kundenantwort.",
               "request_text": "Bitte Verfügbarkeit prüfen.\nKeine Bestellung auslösen."}
    return action, payload


def csv_rows(content):
    return list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline=""), delimiter=";"))


def test_maintenance_csv_contains_saved_internal_snapshot_in_one_excel_readable_row():
    action, payload = snapshot()
    content = build_csv_export(action, payload)
    assert content.startswith(b"\xef\xbb\xbf")
    rows = csv_rows(content)
    assert len(rows) == 1
    row = rows[0]
    assert row["Vorgang_ID"] == "8"
    assert row["Aktion_ID"] == "17"
    assert row["Typ"] == action["action_type"]
    assert row["Status"] == "Entwurf"
    assert row["Erstellt_am"] == action["created_at"]
    assert row["Kunde"] == payload["customer"]
    assert row["Kunden_E-Mail"] == payload["recipient"]
    assert row["Betreff"] == payload["request_subject"]
    assert row["Priorität"] == payload["priority"]
    assert row["Artikelnummer"] == "PN-001"
    assert row["Bestandsdetails"] == payload["inventory_detail"]
    assert row["Interner_Text"] == payload["internal_note"]
    assert row["Originalanfrage"] == payload["request_text"]
    assert row["Menge"] == row["Einheit"] == ""
    assert payload["customer_response"] not in content.decode("utf-8-sig")
    assert payload["body"] not in content.decode("utf-8-sig")
    assert build_csv_export(action, json.loads(json.dumps(payload))) == content


@pytest.mark.parametrize("action_type", ("Support-Ticket", "E-Mail-Antwort", "unbekannt"))
def test_csv_rejects_actions_that_do_not_have_a_csv_handoff(action_type):
    action, payload = snapshot(action_type)
    with pytest.raises(ValueError, match="kein CSV-Export"):
        build_csv_export(action, payload)


@pytest.mark.parametrize("untrusted", ("=1+1", "+cmd", "-1+2", "@SUM(A1)", " \t=1+1", "\rText", "\nText", "\tText", " \x00Text"))
def test_csv_prevents_spreadsheet_formula_execution_in_all_untrusted_text_fields(untrusted):
    action, payload = snapshot()
    fields = ("customer", "recipient", "request_subject", "category", "priority", "spare_part_ref",
              "requested_quantity", "unit", "inventory_status", "inventory_detail", "internal_note", "request_text")
    payload.update(dict.fromkeys(fields, untrusted))
    row = csv_rows(build_csv_export(action, payload))[0]
    assert row["Vorgang_ID"] == "8"
    assert row["Aktion_ID"] == "17"
    for key, value in row.items():
        if key not in {"Vorgang_ID", "Aktion_ID", "Typ", "Status", "Erstellt_am"}:
            assert value == "'" + untrusted


def test_csv_uses_only_explicit_quantity_and_does_not_extract_or_infer_one():
    action, payload = snapshot()
    payload["request_text"] = "Bitte 2 Pneumatiksets PN-001 anfragen."
    assert csv_rows(build_csv_export(action, payload))[0]["Menge"] == ""
    payload.update(requested_quantity=2, unit="SATZ")
    row = csv_rows(build_csv_export(action, payload))[0]
    assert (row["Menge"], row["Einheit"]) == ("2", "SATZ")


@pytest.mark.parametrize("action_type", sorted(CSV_ACTIONS))
def test_csv_download_uses_immutable_snapshot_and_enforces_request_ownership(tmp_path, action_type):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024 * 1024, "alice", "http://unused", "", "chat-model")
    with TestClient(create_app(settings)) as client:
        created = client.post("/requests", data={
            "customer_name": "Müller Anlagenbau", "customer_email": "kunde@example.org",
            "subject": "Information zum Pneumatikset", "request_text": "Bitte Verfügbarkeit prüfen.", "intent": "analyze",
        }, follow_redirects=False)
        url = created.headers["location"].split("#")[0]
        reviewed = client.post(url + "/review", data={
            "category": "Anfrage", "priority": "normal", "response_text": "Kundenantwort separat.",
            "intent": "delegate", "action_type": action_type, "internal_note": "Interne Prüfung; kein Auftrag ausgelöst.",
        }, follow_redirects=False)
        assert reviewed.status_code == 303
        with client.app.state.database.connect() as connection:
            action = dict(connection.execute("SELECT * FROM service_actions WHERE action_type=? ORDER BY id DESC LIMIT 1", (action_type,)).fetchone())
        download_url = f'{url}/actions/{action["id"]}/csv-download'
        downloaded = client.get(download_url)
        assert downloaded.status_code == 200
        assert downloaded.headers["content-type"].startswith("text/csv")
        assert downloaded.headers["content-disposition"].endswith('.csv"')
        row = csv_rows(downloaded.content)[0]
        if action_type == "Materialbestellung":
            assert row["Vorgangsnummer"] == str(action["service_request_id"])
            assert row["Bestellreferenz"] == f'SKIP-SRV-{action["service_request_id"]}-EK'
            assert "Interner_Text" not in row and "Originalanfrage" not in row
            assert "Interne Prüfung; kein Auftrag ausgelöst." not in downloaded.content.decode("utf-8-sig")
        elif action_type == "Vertriebsanfrage":
            assert row["Vorgangsnummer"] == str(action["service_request_id"])
            assert row["Kunde"] == "Müller Anlagenbau"
            assert row["E-Mail"] == "kunde@example.org"
            assert "Typ" not in row and "Interner_Text" not in row
            assert "Interne Prüfung; kein Auftrag ausgelöst." not in downloaded.content.decode("utf-8-sig")
        else:
            assert row["Typ"] == action_type
            assert row["Interner_Text"] == "Interne Prüfung; kein Auftrag ausgelöst."
        if action_type != "Materialbestellung":
            assert row["Betreff"] == "Information zum Pneumatikset"
        assert "Kundenantwort separat." not in downloaded.content.decode("utf-8-sig")
        with client.app.state.database.connect() as connection:
            connection.execute("UPDATE service_requests SET customer_name='Geänderter Kunde', subject='Neuer Betreff', internal_note='Neue Notiz', request_text='Neue Angaben' WHERE id=?", (action["service_request_id"],))
        assert client.get(download_url).content == downloaded.content
        assert client.get(download_url, headers={"X-User": "bob"}).status_code == 404
        assert client.get(download_url.replace(url, "/requests/999999", 1)).status_code == 404


@pytest.mark.parametrize("action_type", ("Support-Ticket", "E-Mail-Antwort"))
def test_csv_download_is_unavailable_for_non_csv_actions(tmp_path, action_type):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024 * 1024, "alice", "http://unused", "", "chat-model")
    with TestClient(create_app(settings)) as client:
        created = client.post("/requests", data={
            "customer_name": "Kunde", "customer_email": "kunde@example.org", "subject": "Information",
            "request_text": "Bitte Informationen senden.", "intent": "analyze",
        }, follow_redirects=False)
        url = created.headers["location"].split("#")[0]
        reviewed = client.post(url + "/review", data={
            "category": "Anfrage", "priority": "normal", "response_text": "Separate Kundenantwort.", "intent": "follow_up",
        }, follow_redirects=False)
        assert reviewed.status_code == 303
        assert client.post(url + "/actions", data={"action_type": action_type, "internal_note": "Intern prüfen."}, follow_redirects=False).status_code == 303
        with client.app.state.database.connect() as connection:
            action_id = connection.execute("SELECT id FROM service_actions WHERE action_type=? ORDER BY id DESC LIMIT 1", (action_type,)).fetchone()[0]
        assert client.get(f"{url}/actions/{action_id}/csv-download").status_code == 404
