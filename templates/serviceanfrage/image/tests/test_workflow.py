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
        home = client.get("/intern")
        assert 'href="/knowledge"' in home.text
        assert "RAG-Wissensbasis" not in home.text
        assert "servicewissen.txt" not in home.text
        assert "servicewissen.txt" in client.get("/knowledge").text
        assert "servicewissen.txt" not in client.get("/knowledge", headers={"X-User": "other@example.org"}).text
        assert "P-100" not in home.text
        assert "P-100" in client.get("/inventory").text

        created = client.post("/requests", data={
            "customer_name": "Muster GmbH", "customer_email": "kunde@example.org", "subject": "Dringendes Ersatzteil",
            "request_text": "Wegen Produktionsstillstand benötigen wir das Ersatzteil Artikelnummer P-100 sofort.",
        }, follow_redirects=False)
        assert created.status_code == 303
        request_url = created.headers["location"]
        request_id = int(request_url.rsplit("/", 1)[-1])
        assert client.get(request_url, headers={"X-User": "other@example.org"}).status_code == 404
        assert client.post(f"{request_url}/actions", data={"action_type": "Support-Ticket"}).status_code == 409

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

        assert item["processing_method"] == "delegate"
        assert item["selected_action"] == "Materialbestellung"
        assert item["status"] == "Aktion erstellt"
        reviewed = client.post(f"{request_url}/review", data={
            "category": "Ersatzteil", "priority": "hoch", "response_text": item["response_text"] + "\n\nWir melden uns morgen mit einem Zwischenstand.",
            "intent": "follow_up",
        }, follow_redirects=False)
        assert reviewed.status_code == 303
        assert reviewed.headers["location"] == f"{request_url}#actions"

        for action_type in ("E-Mail-Antwort", "Materialbestellung"):
            assert client.post(f"{request_url}/actions", data={"action_type": action_type, "internal_note": "Bitte priorisiert prüfen"}, follow_redirects=False).status_code == 303
        with client.app.state.database.connect() as connection:
            actions = connection.execute("SELECT * FROM service_actions WHERE service_request_id=? ORDER BY id", (request_id,)).fetchall()
        assert {row["action_type"] for row in actions} == {"E-Mail-Antwort", "Materialbestellung"}
        email_action = next(row for row in actions if row["action_type"] == "E-Mail-Antwort")
        download = client.get(f"{request_url}/actions/{email_action['id']}/download")
        assert download.status_code == 200
        assert download.headers["content-type"].startswith("message/rfc822")
        assert b"kunde@example.org" in download.content

        assert client.post(f"{request_url}/resolve", data={"response_text": "     "}).status_code == 422
        resolved = client.post(
            f"{request_url}/resolve",
            data={"response_text": "Final geprüfte und angepasste Kundenantwort."},
            follow_redirects=False,
        )
        assert resolved.status_code == 303
        assert resolved.headers["location"] == f"{request_url}#resolution"
        with client.app.state.database.connect() as connection:
            solved = connection.execute("SELECT * FROM service_requests WHERE id=?", (request_id,)).fetchone()
            resolution = connection.execute("SELECT * FROM service_actions WHERE service_request_id=? AND status='Versandbereit'", (request_id,)).fetchone()
        assert solved["status"] == "Gelöst"
        assert solved["response_text"] == "Final geprüfte und angepasste Kundenantwort."
        assert solved["resolved_at"]
        assert resolution
        solved_page = client.get(request_url)
        solved_review = solved_page.text.split('id="review"', 1)[1].split('id="actions"', 1)[0]
        assert "Abgeschlossen" in solved_review
        assert 'name="intent"' not in solved_review
        assert client.post(f"{request_url}/resolve", data={"response_text": "Noch eine Antwort"}).status_code == 409
        with client.app.state.database.connect() as connection:
            resolution_count = connection.execute("SELECT COUNT(*) FROM service_actions WHERE service_request_id=? AND status='Versandbereit'", (request_id,)).fetchone()[0]
        assert resolution_count == 1
        assert client.post(f"{request_url}/actions/{resolution['id']}/send").status_code == 409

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
        with client.app.state.database.connect() as connection:
            item = connection.execute("SELECT * FROM service_requests").fetchone()
        client.post(f"{request_url}/review", data={
            "category": item["category"], "priority": item["priority"], "response_text": item["response_text"], "intent": "resolve",
        })
        assert client.post(f"{request_url}/processing", data={
            "category": item["category"], "priority": item["priority"], "action_type": "Vertriebsanfrage", "processing_method": "complete",
        }).status_code == 200
        approved = client.get(request_url)
        assert "Anfrage abschließen</button>" in approved.text


def test_review_offers_three_direct_actions_without_checkboxes(tmp_path):
    with TestClient(create_app(settings_for(tmp_path))) as client:
        created = client.post("/requests", data={
            "customer_name": "Kunde", "customer_email": "kunde@example.org", "subject": "Dokumentation",
            "request_text": "Bitte senden Sie uns bei Gelegenheit das Handbuch zur Anlage.",
        }, follow_redirects=False)
        request_url = created.headers["location"]
        request_id = int(request_url.rsplit("/", 1)[-1])
        unavailable = client.post(f"{request_url}/review", data={
            "category": "Anfrage", "priority": "niedrig", "response_text": "Antwort vor der Analyse", "intent": "follow_up",
        })
        assert unavailable.status_code == 409
        client.post(f"{request_url}/analyze")

        page = client.get(request_url)
        review_markup = page.text.split('id="review"', 1)[1].split('id="actions"', 1)[0]
        assert "Ich habe Klassifikation, Quellen, Bestand und Antworttext fachlich geprüft." not in review_markup
        assert "Anfrage kann mit dieser Antwort direkt gelöst werden" not in review_markup
        assert "Antwort verbindlich freigeben" not in review_markup
        assert 'type="checkbox"' not in review_markup
        selection = page.text.split('id="processing-form"', 1)[1].split('</form>', 1)[0]
        assert selection.count('name="processing_method"') == 3
        assert 'name="response_text"' not in selection
        assert 'name="response_text"' not in page.text
        chosen = client.post(f"{request_url}/processing", data={"category": "Anfrage", "priority": "niedrig", "action_type": "Vertriebsanfrage", "processing_method": "complete"})
        assert chosen.status_code == 200
        assert chosen.text.count('name="response_text"') == 1
        assert 'value="complete">Anfrage abschließen</button>' in chosen.text
        assert 'name="intent" value="delegate"' not in chosen.text
        review_data = {"category": "Anfrage", "priority": "niedrig", "response_text": "Bearbeitete Antwort für den Kunden."}
        assert client.post(f"{request_url}/review", data={**review_data, "response_text": "     ", "intent": "follow_up"}).status_code == 422
        saved = client.post(f"{request_url}/review", data={**review_data, "intent": "save"}, follow_redirects=False)
        assert saved.status_code == 303
        assert saved.headers["location"] == f"{request_url}#review"
        with client.app.state.database.connect() as connection:
            item = connection.execute("SELECT * FROM service_requests WHERE id=?", (request_id,)).fetchone()
        assert item["status"] == "Aktion erstellt"
        assert item["processing_method"] == "complete"
        assert not item["resolved_at"]
        assert item["response_text"] == review_data["response_text"]
        assert item["direct_solution"] == 0

        follow_up = client.post(f"{request_url}/review", data={**review_data, "intent": "follow_up"}, follow_redirects=False)
        assert follow_up.status_code == 303
        assert follow_up.headers["location"] == f"{request_url}#actions"
        with client.app.state.database.connect() as connection:
            item = connection.execute("SELECT * FROM service_requests WHERE id=?", (request_id,)).fetchone()
        assert item["status"] == "Freigegeben"
        assert item["direct_solution"] == 0

        resolve = client.post(f"{request_url}/review", data={**review_data, "intent": "resolve"}, follow_redirects=False)
        assert resolve.status_code == 303
        assert resolve.headers["location"] == f"{request_url}#resolution"
        with client.app.state.database.connect() as connection:
            item = connection.execute("SELECT * FROM service_requests WHERE id=?", (request_id,)).fetchone()
        assert item["status"] == "Freigegeben"
        assert item["direct_solution"] == 1


def test_resolved_ticket_can_be_sent_via_button_without_extra_confirmation(tmp_path, monkeypatch):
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
        with client.app.state.database.connect() as connection:
            item = connection.execute("SELECT * FROM service_requests").fetchone()
        client.post(f"{request_url}/review", data={
            "category": item["category"], "priority": item["priority"], "response_text": item["response_text"], "intent": "resolve",
        })
        client.post(f"{request_url}/processing", data={
            "category": item["category"], "priority": item["priority"], "action_type": "Support-Ticket", "processing_method": "complete",
        })
        review_page = client.get(request_url)
        open_resolution = review_page.text.split('id="resolution"', 1)[1].split('<details class="card accordion audit"', 1)[0]
        assert "Ich habe Inhalt, Empfänger, Klassifikation und Bestandsangaben geprüft" not in open_resolution
        assert 'name="confirm"' not in open_resolution
        assert 'type="checkbox"' not in open_resolution
        assert "Anfrage abschließen</button>" in open_resolution

        client.post(f"{request_url}/resolve", data={"response_text": "Geprüfte finale Antwort."})
        with client.app.state.database.connect() as connection:
            action = connection.execute("SELECT * FROM service_actions WHERE status='Versandbereit'").fetchone()
        resolved_page = client.get(request_url)
        resolved_section = resolved_page.text.split('id="resolution"', 1)[1].split('<details class="card accordion audit"', 1)[0]
        assert "Versand ausdrücklich bestätigen" not in resolved_section
        assert 'name="confirm_send"' not in resolved_section
        assert 'type="checkbox"' not in resolved_section
        assert "Ticket lösen und E-Mail-Entwurf erstellen</button>" not in resolved_section
        assert "Jetzt versenden</button>" in resolved_section
        assert f'action="{request_url}/actions/{action["id"]}/send"' in resolved_section

        assert client.post(f"{request_url}/actions/{action['id']}/send", headers={"X-User": "other@example.org"}).status_code == 404
        assert sent_messages == []
        sent = client.post(f"{request_url}/actions/{action['id']}/send", follow_redirects=False)
        assert sent.status_code == 303
        assert len(sent_messages) == 1
        assert sent_messages[0]["To"] == "kunde@example.org"
        assert "Geprüfte finale Antwort" in sent_messages[0].get_content()
        with client.app.state.database.connect() as connection:
            action_status = connection.execute("SELECT status FROM service_actions WHERE id=?", (action["id"],)).fetchone()[0]
            request_row = connection.execute("SELECT resolution_sent_at FROM service_requests").fetchone()
        assert action_status == "Versendet"
        assert request_row["resolution_sent_at"]
        assert client.post(f"{request_url}/actions/{action['id']}/send").status_code == 409
        assert len(sent_messages) == 1



def test_streamlined_create_delegate_and_complete(tmp_path):
    import json
    with TestClient(create_app(settings_for(tmp_path))) as client:
        home = client.get("/intern").text
        assert 'id="service-requests"' in home
        assert 'href="/anfrage"' in home
        assert 'name="request_text"' not in home
        created = client.post("/requests", data={
            "customer_name": "Kunde", "customer_email": "kunde@example.org", "subject": "Wartung",
            "request_text": "Bitte planen Sie eine Wartung der Anlage.", "intent": "analyze",
        }, follow_redirects=False)
        assert created.status_code == 303
        url = created.headers["location"].split("#")[0]
        page = client.get(url).text
        assert 'name="response_text"' not in page
        assert 'id="processing-form"' in page
        data = {"category": "Wartung", "priority": "hoch", "response_text": "Wir planen Ihre Wartung.", "intent": "delegate",
                "action_type": "Wartungsauftrag", "internal_note": "Termin abstimmen"}
        assert client.post(url + "/review", data=data, headers={"X-User": "other"}).status_code == 404
        assert client.post(url + "/review", data={**data, "action_type": "invalid"}).status_code == 422
        assert client.post(url + "/review", data=data).status_code == 200
        with client.app.state.database.connect() as c:
            item = c.execute("SELECT * FROM service_requests").fetchone()
            action = c.execute("SELECT * FROM service_actions").fetchone()
        assert item["status"] == "Aktion erstellt"
        payload = json.loads(action["payload"])
        assert payload["body"] == data["internal_note"]
        assert payload["customer_response"] == data["response_text"]
        assert payload["internal_note"] == "Termin abstimmen"
        assert payload["priority"] == "hoch"
        assert client.post(url + "/analyze").status_code == 409
        final = {**data, "response_text": "Die Wartung ist abgeschlossen.", "intent": "complete"}
        done = client.post(url + "/review", data=final)
        assert done.status_code == 200
        assert "Antwort noch nicht versendet" in done.text
        assert 'name="response_text"' not in done.text
        with client.app.state.database.connect() as c:
            item = c.execute("SELECT * FROM service_requests").fetchone()
            action = c.execute("SELECT * FROM service_actions WHERE status='Versandbereit'").fetchone()
        assert item["status"] == "Gelöst"
        assert item["resolution_sent_at"] is None
        assert json.loads(action["payload"])["body"] == final["response_text"]
        assert client.post(url + "/review", data=final).status_code == 409
