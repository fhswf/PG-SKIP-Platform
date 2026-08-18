from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.config import Settings
from app.main import create_app


def settings_for(tmp_path):
    return Settings(tmp_path, tmp_path / "service.db", 1024 * 1024, "service@example.org", "http://unused", "", "chat-model")


def test_complete_service_request_workflow_with_rag_inventory_and_actions(tmp_path):
    stock_file = BytesIO()
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Artikelnummer", "Bezeichnung", "Bestand", "Einheit"])
    sheet.append(["P-100", "Dichtungssatz Hydraulik", 0, "Stk."])
    workbook.save(stock_file)

    with TestClient(create_app(settings_for(tmp_path))) as client:
        assert client.post(
            "/knowledge",
            files={"file": ("servicewissen.txt", b"Beim Ersatzteil P-100 ist die Dichtungsgroesse anhand der Seriennummer zu pruefen.", "text/plain")},
            follow_redirects=False,
        ).status_code == 303
        assert client.post(
            "/inventory/import",
            files={"file": ("bestand.xlsx", stock_file.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            follow_redirects=False,
        ).status_code == 303
        home = client.get("/")
        assert "RAG-Wissensbasis" in home.text
        assert "P-100" in home.text

        created = client.post("/requests", data={
            "customer_name": "Muster GmbH", "customer_email": "kunde@example.org", "subject": "Dringendes Ersatzteil",
            "request_text": "Wegen Produktionsstillstand benötigen wir das Ersatzteil Artikelnummer P-100 sofort.",
        }, follow_redirects=False)
        assert created.status_code == 303
        request_url = created.headers["location"]
        request_id = int(request_url.rsplit("/", 1)[-1])
        assert client.get(request_url, headers={"X-User": "other@example.org"}).status_code == 404

        analyzed = client.post(f"{request_url}/analyze", follow_redirects=False)
        assert analyzed.status_code == 303
        with client.app.state.database.connect() as connection:
            item = connection.execute("SELECT * FROM service_requests WHERE id=?", (request_id,)).fetchone()
            matches = connection.execute("SELECT * FROM rag_matches WHERE service_request_id=?", (request_id,)).fetchall()
        assert item["category"] == "Ersatzteil"
        assert item["priority"] == "hoch"
        assert item["spare_part_ref"] == "P-100"
        assert item["inventory_status"] == "nicht verfügbar"
        assert "derzeit nicht auf Lager" in item["response_text"]
        assert item["analysis_mode"] == "Regelbasiert + lokales RAG"
        assert matches

        reviewed = client.post(f"{request_url}/review", data={
            "category": "Ersatzteil", "priority": "hoch", "response_text": item["response_text"] + "\n\nWir melden uns morgen mit einem Zwischenstand.",
        }, follow_redirects=False)
        assert reviewed.status_code == 303
        assert client.post(f"{request_url}/actions", data={"action_type": "Support-Ticket"}).status_code == 409
        assert client.post(f"{request_url}/approve", follow_redirects=False).status_code == 303

        for action_type in ("E-Mail-Antwort", "Wartungsauftrag", "Support-Ticket"):
            assert client.post(f"{request_url}/actions", data={"action_type": action_type, "internal_note": "Bitte priorisiert prüfen"}, follow_redirects=False).status_code == 303
        with client.app.state.database.connect() as connection:
            actions = connection.execute("SELECT * FROM service_actions WHERE service_request_id=? ORDER BY id", (request_id,)).fetchall()
        assert {row["action_type"] for row in actions} == {"E-Mail-Antwort", "Wartungsauftrag", "Support-Ticket"}
        email_action = next(row for row in actions if row["action_type"] == "E-Mail-Antwort")
        download = client.get(f"{request_url}/actions/{email_action['id']}/download")
        assert download.status_code == 200
        assert download.headers["content-type"].startswith("message/rfc822")
        assert b"kunde@example.org" in download.content

        assert client.post(f"{request_url}/resolve", data={"response_text": "Final geprüfte Antwort"}).status_code == 409
        resolved = client.post(
            f"{request_url}/resolve",
            data={"response_text": "Final geprüfte und angepasste Kundenantwort.", "confirm": "true"},
            follow_redirects=False,
        )
        assert resolved.status_code == 303
        with client.app.state.database.connect() as connection:
            solved = connection.execute("SELECT * FROM service_requests WHERE id=?", (request_id,)).fetchone()
            resolution = connection.execute("SELECT * FROM service_actions WHERE service_request_id=? AND status='Versandbereit'", (request_id,)).fetchone()
        assert solved["status"] == "Gelöst"
        assert solved["response_text"] == "Final geprüfte und angepasste Kundenantwort."
        assert solved["resolved_at"]
        assert resolution
        assert client.post(f"{request_url}/actions/{resolution['id']}/send", data={"confirm_send": "true"}).status_code == 409

        assert client.post(f"{request_url}/delete", follow_redirects=False).status_code == 303
        assert client.get(request_url).status_code == 404


def test_direct_general_request_recommends_email(tmp_path):
    with TestClient(create_app(settings_for(tmp_path))) as client:
        created = client.post("/requests", data={
            "customer_name": "Kunde", "customer_email": "kunde@example.org", "subject": "Dokumentation",
            "request_text": "Bitte senden Sie uns bei Gelegenheit das Handbuch zur Anlage.",
        }, follow_redirects=False)
        request_url = created.headers["location"]
        client.post(f"{request_url}/analyze")
        page = client.get(request_url)
        assert "Anfrage" in page.text
        assert "niedrig" in page.text
        assert "Empfehlung:" not in page.text
        client.post(f"{request_url}/approve")
        approved = client.get(request_url)
        assert "Empfehlung:</strong> E-Mail-Antwort" in approved.text


def test_resolved_ticket_can_only_be_sent_after_explicit_confirmation(tmp_path, monkeypatch):
    sent_messages = []

    class FakeSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            pass

        def send_message(self, message):
            sent_messages.append(message)

    monkeypatch.setattr("app.main.smtplib.SMTP", FakeSMTP)
    settings = Settings(tmp_path, tmp_path / "service.db", 1024 * 1024, "service@example.org", "http://unused", "", "chat-model", smtp_host="smtp.test", smtp_starttls=False)
    with TestClient(create_app(settings)) as client:
        created = client.post("/requests", data={
            "customer_name": "Kunde", "customer_email": "kunde@example.org", "subject": "Frage",
            "request_text": "Bitte senden Sie uns Informationen zur Dokumentation.",
        }, follow_redirects=False)
        request_url = created.headers["location"]
        client.post(f"{request_url}/analyze")
        client.post(f"{request_url}/approve")
        client.post(f"{request_url}/resolve", data={"response_text": "Geprüfte finale Antwort.", "confirm": "true"})
        with client.app.state.database.connect() as connection:
            action = connection.execute("SELECT * FROM service_actions WHERE status='Versandbereit'").fetchone()
        assert client.post(f"{request_url}/actions/{action['id']}/send").status_code == 409
        sent = client.post(f"{request_url}/actions/{action['id']}/send", data={"confirm_send": "true"}, follow_redirects=False)
        assert sent.status_code == 303
        assert len(sent_messages) == 1
        assert sent_messages[0]["To"] == "kunde@example.org"
        assert "Geprüfte finale Antwort" in sent_messages[0].get_content()
        with client.app.state.database.connect() as connection:
            action_status = connection.execute("SELECT status FROM service_actions WHERE id=?", (action["id"],)).fetchone()[0]
            request_row = connection.execute("SELECT resolution_sent_at FROM service_requests").fetchone()
        assert action_status == "Versendet"
        assert request_row["resolution_sent_at"]
