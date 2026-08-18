import time
from io import BytesIO

from fastapi.testclient import TestClient
from docx import Document
from openpyxl import load_workbook, Workbook

from app.config import Settings
from app.db import Database, now
from app.main import create_app


def test_complete_offer_workflow(tmp_path, monkeypatch):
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
    settings = Settings(
        data_dir=tmp_path,
        database_path=tmp_path / "test.db",
        max_upload_bytes=1024 * 1024,
        default_user="tester@example.org",
        litellm_base_url="http://unused",
        litellm_api_key="",
        litellm_model="chat-model",
        smtp_host="smtp.test",
        smtp_starttls=False,
    )
    application = create_app(settings)
    with TestClient(application) as client:
        response = client.post("/processes", data={
            "customer": "Muster GmbH",
            "project_name": "Montagelinie",
            "offer_number": "A-2026-42",
            "language": "de",
            "currency": "EUR",
        }, follow_redirects=False)
        assert response.status_code == 303
        process_url = response.headers["location"]
        process_id = int(process_url.rsplit("/", 1)[-1])

        response = client.post(
            f"{process_url}/documents",
            files={"file": ("lastenheft.txt", b"Die Anlage muss 200 Teile pro Stunde verarbeiten.", "text/plain")},
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert client.post(f"{process_url}/analyze", follow_redirects=False).status_code == 303

        for _ in range(30):
            state = client.get(f"{process_url}/status").json()
            if state["status"] != "Analyse läuft":
                break
            time.sleep(0.1)
        assert state["status"] == "Anforderungen zu prüfen"
        assert state["job"]["result_mode"] == "Regelbasiert"
        assert "LITELLM_API_KEY" in state["job"]["warning"]

        with application.state.database.connect() as connection:
            requirement_row = connection.execute("SELECT id, requirement_text FROM requirements WHERE process_id=?", (process_id,)).fetchone()
        detail_page = client.get(process_url)
        assert all(category in detail_page.text for category in ("Material", "Kaufmännische Anforderung", "Kundenseitige Leistungen"))
        assert client.post(
            f"{process_url}/requirements/{requirement_row['id']}",
            data={"requirement_text": requirement_row["requirement_text"], "category": "Technisch"},
        ).status_code == 422

        assert client.post(f"{process_url}/approve", follow_redirects=False).status_code == 303
        assert client.post(f"{process_url}/generate", data={"template_id": ""}, follow_redirects=False).status_code == 303

        with application.state.database.connect() as connection:
            process = connection.execute("SELECT * FROM offer_processes WHERE id=?", (process_id,)).fetchone()
            artifacts = connection.execute("SELECT * FROM generated_artifacts WHERE process_id=? ORDER BY id", (process_id,)).fetchall()
            sections = connection.execute("SELECT * FROM draft_sections WHERE process_id=? ORDER BY id", (process_id,)).fetchall()
            bom_items = connection.execute("SELECT * FROM bom_items WHERE process_id=? ORDER BY id", (process_id,)).fetchall()
        assert process["status"] == "Entwurf erstellt"
        assert {row["artifact_type"] for row in artifacts} == {"Angebot", "Technische Beschreibung", "Materialvorschlag"}
        assert {row["section_type"] for row in sections} == {"material", "commercial", "customer"}
        assert bom_items

        rendered_detail = client.get(process_url).text
        assert rendered_detail.count('class="card accordion"') == 7
        assert 'data-accordion-id="requirements"' in rendered_detail
        assert 'class="requirement-item"' in rendered_detail
        assert rendered_detail.count('class="sub-accordion"') == 3
        assert 'class="inventory-item"' in rendered_detail
        assert "sessionStorage" in rendered_detail

        offer_section = next(row for row in sections if row["section_type"] == "commercial")
        response = client.post(
            f"{process_url}/sections/{offer_section['id']}",
            data={"title": "Unser Angebot", "content": "Bearbeiteter und fachlich geprüfter Angebotstext."},
            follow_redirects=False,
        )
        assert response.status_code == 303

        response = client.post(
            f"{process_url}/bom",
            data={"description": "Zusätzlicher Schaltschrank", "quantity": "2", "unit": "Stk."},
            follow_redirects=False,
        )
        assert response.status_code == 303

        doc_artifacts = [row for row in artifacts if row["artifact_type"] != "Materialvorschlag"]
        response = client.post(
            f"{process_url}/email",
            data={"recipient": "kunde@example.org", "subject": "Angebot A-2026-42", "body": "Anbei unser Angebot.", "attachment_ids": [str(row["id"]) for row in doc_artifacts]},
            follow_redirects=False,
        )
        assert response.status_code == 303
        with application.state.database.connect() as connection:
            email_draft = connection.execute("SELECT * FROM email_drafts WHERE process_id=?", (process_id,)).fetchone()
            attachment_count = connection.execute("SELECT COUNT(*) FROM email_attachments WHERE email_draft_id=?", (email_draft["id"],)).fetchone()[0]
        assert email_draft["status"] == "Entwurf"
        assert attachment_count == 2

        xlsx_artifact = next(row for row in artifacts if row["artifact_type"] == "Materialvorschlag")
        response = client.post(
            f"{process_url}/email",
            data={"recipient": "kunde@example.org", "subject": "Angebot", "body": "Text", "attachment_ids": str(xlsx_artifact["id"])},
        )
        assert response.status_code == 422
        assert client.post(f"{process_url}/email/send", data={}).status_code == 409
        assert client.post(f"{process_url}/email/send", data={"confirm": "true"}, follow_redirects=False).status_code == 303
        assert len(sent_messages) == 1
        assert {part.get_filename() for part in sent_messages[0].iter_attachments()} == {row["filename"] for row in doc_artifacts}
        assert all(not filename.endswith(".xlsx") for filename in (part.get_filename() for part in sent_messages[0].iter_attachments()))
        for artifact in artifacts:
            response = client.get(f"{process_url}/artifacts/{artifact['id']}")
            assert response.status_code == 200
            assert response.content

        xlsx = next(tmp_path.joinpath("exports").glob("*-material.xlsx"))
        workbook = load_workbook(xlsx, read_only=True)
        assert workbook["Materialvorschlag"]["C2"].value.startswith("Die Anlage muss")
        assert workbook["Materialvorschlag"]["C3"].value == "Zusätzlicher Schaltschrank"


def test_owner_cannot_read_other_process(tmp_path):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024, "fallback@example.org", "http://unused", "", "chat-model")
    with TestClient(create_app(settings)) as client:
        created = client.post("/processes", headers={"X-User": "alice@example.org"}, data={
            "customer": "Kunde", "project_name": "Projekt", "offer_number": "1", "language": "de", "currency": "EUR"
        }, follow_redirects=False)
        assert client.get(created.headers["location"], headers={"X-User": "bob@example.org"}).status_code == 404


def test_process_deletion_removes_database_rows_and_owned_files(tmp_path):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024 * 1024, "tester@example.org", "http://unused", "", "chat-model")
    with TestClient(create_app(settings)) as client:
        created = client.post("/processes", data={
            "customer": "Muster GmbH", "project_name": "Abbruch", "offer_number": "DEL-1", "language": "de", "currency": "EUR"
        }, follow_redirects=False)
        process_url = created.headers["location"]
        process_id = int(process_url.rsplit("/", 1)[-1])
        client.post(
            f"{process_url}/documents",
            files={"file": ("kunde.txt", b"Testinhalt", "text/plain")},
            follow_redirects=False,
        )
        export_path = tmp_path / "exports" / "delete-me.docx"
        export_path.write_bytes(b"export")
        with client.app.state.database.connect() as connection:
            upload_name = connection.execute("SELECT stored_name FROM documents WHERE process_id=?", (process_id,)).fetchone()[0]
            connection.execute(
                "INSERT INTO generated_artifacts(process_id, artifact_type, filename, stored_name, created_at) VALUES (?, 'Angebot', 'Angebot.docx', 'delete-me.docx', ?)",
                (process_id, now()),
            )
            connection.execute(
                "INSERT INTO jobs(process_id, job_type, status, created_at, updated_at) VALUES (?, 'analysis', 'running', ?, ?)",
                (process_id, now(), now()),
            )
        upload_path = tmp_path / "uploads" / upload_name
        assert client.post(f"{process_url}/delete").status_code == 409
        assert client.post(f"{process_url}/delete", headers={"X-User": "other@example.org"}).status_code == 404
        with client.app.state.database.connect() as connection:
            connection.execute("DELETE FROM jobs WHERE process_id=?", (process_id,))

        deleted = client.post(f"{process_url}/delete", follow_redirects=False)
        assert deleted.status_code == 303
        assert deleted.headers["location"] == "/"
        assert client.get(process_url).status_code == 404
        assert not upload_path.exists()
        assert not export_path.exists()
        with client.app.state.database.connect() as connection:
            assert connection.execute("SELECT COUNT(*) FROM documents WHERE process_id=?", (process_id,)).fetchone()[0] == 0
            assert connection.execute("SELECT COUNT(*) FROM generated_artifacts WHERE process_id=?", (process_id,)).fetchone()[0] == 0


def test_one_click_processing_analyzes_approves_and_generates(tmp_path):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024 * 1024, "tester@example.org", "http://unused", "", "chat-model")
    with TestClient(create_app(settings)) as client:
        created = client.post("/processes", data={
            "customer": "Muster GmbH", "project_name": "Direktlauf", "offer_number": "AUTO-1", "language": "de", "currency": "EUR"
        }, follow_redirects=False)
        process_url = created.headers["location"]
        process_id = int(process_url.rsplit("/", 1)[-1])
        assert client.post(
            f"{process_url}/documents",
            files={"file": ("lastenheft.txt", b"Die Anlage muss 200 Teile pro Stunde verarbeiten.", "text/plain")},
            follow_redirects=False,
        ).status_code == 303
        assert "Alles automatisch verarbeiten" in client.get(process_url).text
        assert client.post(f"{process_url}/auto-process", data={"template_id": ""}, follow_redirects=False).status_code == 303

        for _ in range(50):
            state = client.get(f"{process_url}/status").json()
            if state["status"] not in {"Analyse läuft", "Automatische Verarbeitung läuft"}:
                break
            time.sleep(0.1)
        assert state["status"] == "Entwurf erstellt"
        assert state["job"]["status"] == "completed"
        assert state["job"]["result_mode"] == "Regelbasiert"

        with client.app.state.database.connect() as connection:
            requirements = connection.execute("SELECT approved FROM requirements WHERE process_id=?", (process_id,)).fetchall()
            sections = connection.execute("SELECT section_type FROM draft_sections WHERE process_id=?", (process_id,)).fetchall()
            artifacts = connection.execute("SELECT artifact_type FROM generated_artifacts WHERE process_id=?", (process_id,)).fetchall()
            bom_count = connection.execute("SELECT COUNT(*) FROM bom_items WHERE process_id=?", (process_id,)).fetchone()[0]
            audit_actions = {row[0] for row in connection.execute("SELECT action FROM audit_events WHERE process_id=?", (process_id,))}
        assert requirements and all(row["approved"] for row in requirements)
        assert {row["section_type"] for row in sections} == {"material", "commercial", "customer"}
        assert {row["artifact_type"] for row in artifacts} == {"Angebot", "Technische Beschreibung", "Materialvorschlag"}
        assert bom_count > 0
        assert "Anforderungen automatisch freigegeben" in audit_actions
        assert "Automatische Verarbeitung abgeschlossen" in audit_actions


def test_internal_price_list_is_owner_scoped_and_prices_the_offer(tmp_path):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024 * 1024, "tester@example.org", "http://unused", "", "chat-model")
    price_file = BytesIO()
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Artikelnummer", "Bezeichnung", "Einzelpreis", "Währung", "Einheit"])
    sheet.append(["S7-1500", "Siemens S7-1500 Steuerung", 1250.0, "EUR", "Stk."])
    workbook.save(price_file)

    with TestClient(create_app(settings)) as client:
        uploaded = client.post(
            "/internal-documents",
            data={"document_type": "Preisliste"},
            files={"file": ("preisliste.xlsx", price_file.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            follow_redirects=False,
        )
        assert uploaded.status_code == 303
        with client.app.state.database.connect() as connection:
            internal = connection.execute("SELECT * FROM internal_documents").fetchone()
            price = connection.execute("SELECT * FROM price_entries").fetchone()
        assert internal["extraction_status"] == "extrahiert · 1 Preise"
        assert price["unit_price"] == 1250.0
        assert client.get(f"/internal-documents/{internal['id']}/download", headers={"X-User": "other@example.org"}).status_code == 404
        assert "1 erkannte Preisposition(en)" in client.get("/").text

        created = client.post("/processes", data={
            "customer": "Muster GmbH", "project_name": "Steuerung", "offer_number": "PREIS-1", "language": "de", "currency": "EUR"
        }, follow_redirects=False)
        process_url = created.headers["location"]
        process_id = int(process_url.rsplit("/", 1)[-1])
        assert client.post(
            f"{process_url}/documents",
            files={"file": ("lastenheft.txt", b"Die Steuerung muss mit einer Siemens S7-1500 ausgefuehrt werden.", "text/plain")},
            follow_redirects=False,
        ).status_code == 303
        assert client.post(f"{process_url}/auto-process", data={"template_id": ""}, follow_redirects=False).status_code == 303
        for _ in range(50):
            state = client.get(f"{process_url}/status").json()
            if state["status"] not in {"Analyse läuft", "Automatische Verarbeitung läuft"}:
                break
            time.sleep(0.1)
        assert state["status"] == "Entwurf erstellt"

        with client.app.state.database.connect() as connection:
            bom_item = connection.execute("SELECT * FROM bom_items WHERE process_id=?", (process_id,)).fetchone()
        assert bom_item["unit_price"] == 1250.0
        assert bom_item["price_currency"] == "EUR"
        assert "preisliste.xlsx" in bom_item["price_source"]

        offer = next(tmp_path.joinpath("exports").glob("*-angebot.docx"))
        offer_document = Document(offer)
        offer_text = "\n".join(cell.text for table in offer_document.tables for row in table.rows for cell in row.cells)
        assert "1,250.00" in offer_text
        material = next(tmp_path.joinpath("exports").glob("*-material.xlsx"))
        material_book = load_workbook(material, data_only=True)
        assert material_book["Materialvorschlag"]["F2"].value == 1250.0
        assert material_book["Materialvorschlag"]["G2"].value == 1250.0


def test_legacy_categories_and_draft_sections_are_migrated(tmp_path):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024, "tester@example.org", "http://unused", "", "chat-model")
    database = Database(settings.database_path)
    database.initialize()
    stamp = now()
    with database.connect() as connection:
        process_id = connection.execute(
            "INSERT INTO offer_processes(owner, customer, project_name, offer_number, language, currency, status, created_at, updated_at) VALUES (?, ?, ?, ?, 'de', 'EUR', 'Entwurf erstellt', ?, ?)",
            ("tester@example.org", "Kunde", "Projekt", "ALT-1", stamp, stamp),
        ).lastrowid
        for sort_order, section_type in enumerate(("offer", "technical", "scope", "customer", "options")):
            connection.execute(
                "INSERT INTO draft_sections(process_id, section_type, title, content, sort_order, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (process_id, section_type, section_type, f"Text {section_type}", sort_order, stamp),
            )
        for category, text in (
            ("Technisch", "Eine S7-1500 ist erforderlich."),
            ("Termin", "Das Angebot muss bis September vorliegen."),
            ("Allgemein", "Die Medien werden kundenseitig bereitgestellt."),
        ):
            connection.execute(
                "INSERT INTO requirements(process_id, category, requirement_text, source_locator, confidence, created_at, updated_at) VALUES (?, ?, ?, 'Test', 0.8, ?, ?)",
                (process_id, category, text, stamp, stamp),
            )

    with TestClient(create_app(settings)):
        with database.connect() as connection:
            categories = {row[0] for row in connection.execute("SELECT category FROM requirements WHERE process_id=?", (process_id,))}
            sections = {row["section_type"]: row["content"] for row in connection.execute("SELECT * FROM draft_sections WHERE process_id=?", (process_id,))}
    assert categories == {"Material", "Kaufmännische Anforderung", "Kundenseitige Leistungen"}
    assert set(sections) == {"material", "commercial", "customer"}
    assert "Text technical" in sections["material"] and "Text scope" in sections["material"]
    assert "Text offer" in sections["commercial"] and "Text options" in sections["commercial"]


def test_template_library_is_reusable_and_owner_scoped(tmp_path):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024 * 1024, "fallback@example.org", "http://unused", "", "chat-model")
    template = Document()
    template.add_heading("Angebot {{ANGEBOTSNUMMER}}", 0)
    content = BytesIO()
    template.save(content)
    with TestClient(create_app(settings)) as client:
        response = client.post(
            "/templates",
            headers={"X-User": "alice@example.org"},
            data={"display_name": "Maschinenbau Standard", "description": "Vorlage für Anlagenangebote"},
            files={"file": ("Firmenvorlage.docx", content.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            follow_redirects=False,
        )
        assert response.status_code == 303
        page = client.get("/", headers={"X-User": "alice@example.org"})
        assert "Maschinenbau Standard" in page.text
        assert "Vorlage für Anlagenangebote" in page.text
        assert "Maschinenbau Standard" not in client.get("/", headers={"X-User": "bob@example.org"}).text

        with client.app.state.database.connect() as connection:
            template_id = connection.execute("SELECT id FROM document_templates WHERE owner=?", ("alice@example.org",)).fetchone()[0]

        detail = client.get(f"/templates/{template_id}", headers={"X-User": "alice@example.org"})
        assert detail.status_code == 200
        assert "Angebot {{ANGEBOTSNUMMER}}" in detail.text
        assert "{{ANGEBOTSNUMMER}}" in detail.text
        assert client.get(f"/templates/{template_id}", headers={"X-User": "bob@example.org"}).status_code == 404

        download = client.get(f"/templates/{template_id}/download", headers={"X-User": "alice@example.org"})
        assert download.status_code == 200
        assert download.content.startswith(b"PK")

        assert client.post(
            f"/templates/{template_id}/metadata",
            headers={"X-User": "alice@example.org"},
            data={"display_name": "Anlagenbau Premium", "description": "Überarbeitete Beschreibung"},
            follow_redirects=False,
        ).status_code == 303

        replacement = Document()
        replacement.add_heading("Projekt {{PROJEKT}}", 0)
        replacement.add_table(rows=1, cols=2).rows[0].cells[0].text = "Kunde {{KUNDE}}"
        replacement_content = BytesIO()
        replacement.save(replacement_content)
        assert client.post(
            f"/templates/{template_id}/replace",
            headers={"X-User": "alice@example.org"},
            files={"file": ("Premium.docx", replacement_content.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            follow_redirects=False,
        ).status_code == 303
        updated_detail = client.get(f"/templates/{template_id}", headers={"X-User": "alice@example.org"})
        assert "Anlagenbau Premium" in updated_detail.text
        assert "Projekt {{PROJEKT}}" in updated_detail.text
        assert "Kunde {{KUNDE}}" in updated_detail.text

        invalid = client.post(
            "/templates",
            headers={"X-User": "alice@example.org"},
            files={"file": ("kaputt.docx", b"kein docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert invalid.status_code == 422

        assert client.post(f"/templates/{template_id}/delete", headers={"X-User": "alice@example.org"}, follow_redirects=False).status_code == 303
        assert client.get(f"/templates/{template_id}", headers={"X-User": "alice@example.org"}).status_code == 404
