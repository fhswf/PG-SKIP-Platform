from dataclasses import replace
from html.parser import HTMLParser
import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.intelligence import AnalysisResult
from app.main import create_app


class Node:
    def __init__(self, tag="", attrs=(), parent=None):
        self.tag, self.attrs, self.parent = tag, dict(attrs), parent
        self.children = []

    def find(self, predicate):
        found = [self] if predicate(self) else []
        for child in self.children:
            if isinstance(child, Node):
                found.extend(child.find(predicate))
        return found

    def text(self, visible=False):
        if visible and ("hidden" in self.attrs or self.tag in {"script", "style"}):
            return ""
        children = self.children
        if visible and self.tag == "details" and "open" not in self.attrs:
            children = [child for child in children if isinstance(child, Node) and child.tag == "summary"]
        return " ".join(child.text(visible) if isinstance(child, Node) else child for child in children)

    def ancestors(self):
        node = self.parent
        while node:
            yield node
            node = node.parent


class Page(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self, html):
        super().__init__()
        self.root = self.current = Node()
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.current)
        self.current.children.append(node)
        if tag not in self.VOID:
            self.current = node

    def handle_endtag(self, tag):
        node = self.current
        while node.parent:
            if node.tag == tag:
                self.current = node.parent
                return
            node = node.parent

    def handle_data(self, text):
        self.current.children.append(text)

    def by_id(self, value):
        return self.root.find(lambda n: n.attrs.get("id") == value)[0]


@pytest.fixture
def client(tmp_path):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024 * 1024, "service@example.org", "http://unused", "", "chat-model", smtp_host="smtp.test", litellm_enabled=False)
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def create_request(client, analyze=False):
    response = client.post("/requests", data={
        "customer_name": "Muster GmbH", "customer_email": "kunde@example.org", "subject": "Wartung der Anlage",
        "request_text": "Bitte planen Sie die Wartung für unsere Anlage und stimmen Sie einen Termin ab.",
        "intent": "analyze" if analyze else "save",
    }, follow_redirects=False)
    assert response.status_code == 303
    return response.headers["location"].split("#", 1)[0]


def stages(page):
    return page.root.find(lambda n: "service-stage" in n.attrs.get("class", "").split())


def choose_processing(client, url, method, action_type="Wartungsauftrag", category="Wartung"):
    response = client.post(url + "/processing", data={
        "processing_method": method, "category": category, "priority": "normal", "action_type": action_type,
    }, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"].endswith("#resolution")
    return Page(client.get(url).text)


def execute(client, url, method, **changes):
    data = {"category": "Wartung", "priority": "normal", "processing_method": method,
            "action_type": "Wartungsauftrag", "intent": method}
    data.update({"internal_note": "Wartungsumfang und Termin intern prüfen."} if method == "delegate" else
                {"response_text": "Wann wurde die Anlage zuletzt gewartet?" if method == "inquire" else "Die Wartung wurde erfolgreich abgeschlossen."})
    return client.post(url + "/review", data={**data, **changes})


def test_new_request_shows_three_navigable_steps_and_one_analysis_action(client):
    url = create_request(client)
    page = Page(client.get(url).text)
    assert [node.attrs["id"] for node in stages(page)] == ["request", "review", "resolution"]
    assert [node.attrs["id"] for node in stages(page) if "open" in node.attrs] == ["request"]
    navigation = page.root.find(lambda n: n.tag == "nav" and n.attrs.get("aria-label") == "Serviceanfrage")[0]
    links = navigation.find(lambda n: n.tag == "a")
    assert [node.attrs["href"] for node in links] == ["#request", "#review", "#resolution"]
    assert [node.text().strip() for node in links] == ["1. Anfrage analysieren", "2. Weiterverarbeitung", "3. Ausführung prüfen"]
    forms = page.by_id("request").find(lambda n: n.tag == "form")
    assert len(forms) == 1 and forms[0].attrs["action"] == url + "/analyze"
    assert "data-analysis-form" in forms[0].attrs
    assert forms[0].find(lambda n: n.tag == "button")[0].text().strip() == "Anfrage analysieren"
    assert forms[0].find(lambda n: n.attrs.get("role") == "status" and "hidden" in n.attrs)
    delete = page.root.find(lambda n: n.tag == "form" and n.attrs.get("action") == url + "/delete")[0]
    assert not any(node.tag == "details" for node in delete.ancestors())
    assert "Anfrage löschen" in page.root.text(visible=True)
    assert not page.root.find(lambda n: n.tag == "textarea")
    assert len(page.root.find(lambda n: n.attrs.get("id") == "actions")) == 1


def test_analysis_opens_execution_with_readonly_classification_and_only_optional_adjustments(client):
    assert client.post("/knowledge", files={"file": ("wartung.txt", b"Die Wartung der Anlage umfasst Filterwechsel und Schmierung.", "text/plain")}).status_code == 200
    url = create_request(client, analyze=True)
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET analysis_warning=? WHERE id=?", ("Interner Diagnosehinweis nicht anzeigen", int(url.rsplit("/", 1)[1])))
    page = Page(client.get(url).text)
    review = page.by_id("review")
    assert [node.attrs["id"] for node in stages(page) if "open" in node.attrs] == ["resolution"]
    assert "Anliegen in Kürze" in review.text()
    assert "Ohne KI erstellt" in review.text()
    assert not review.find(lambda n: n.tag == "textarea")
    adjustments = page.by_id("processing-adjustments")
    assert "open" not in adjustments.attrs
    assert adjustments.find(lambda n: n.tag == "summary")[0].text() == "Weiterverarbeitung ändern"
    assert "Änderungen übernehmen" not in adjustments.text(visible=True)
    overview = review.find(lambda n: n.tag == "dl" and "processing-overview" in n.attrs.get("class", "").split())
    assert len(overview) == 1
    assert "Wartung" in overview[0].text() and "normal" in overview[0].text()
    assert "Intern weitergeben" in overview[0].text() and "Wartungsauftrag" in overview[0].text()
    assert not overview[0].find(lambda n: n.tag in {"form", "input", "select", "button"})
    assert "wartung.txt" not in page.root.text()
    assert "Quellen und Analysehinweise" not in page.root.text()
    assert "Regelbasiert + lokales RAG" not in review.text()
    assert "Interner Diagnosehinweis nicht anzeigen" not in page.root.text()
    assert "Filterwechsel und Schmierung" not in page.root.text()
    assert not page.root.find(lambda n: "analysis-evidence" in n.attrs.get("class", "").split())
    assert not page.root.find(lambda n: n.tag == "a" and n.attrs.get("href", "").startswith("/knowledge/"))
    form = page.by_id("processing-form")
    assert form.attrs["action"] == url + "/processing"
    radios = form.find(lambda n: n.tag == "input" and n.attrs.get("type") == "radio")
    assert [node.attrs["value"] for node in radios] == ["delegate", "inquire", "complete"]
    assert len([node for node in radios if "checked" in node.attrs]) == 1
    assert [node.attrs["value"] for node in page.by_id("forwarding-type").find(lambda n: n.tag == "option")] == [
        "Support-Ticket", "Materialbestellung", "Wartungsauftrag", "Vertriebsanfrage",
    ]
    assert [node.text().strip() for node in form.find(lambda n: n.tag == "button")] == ["Änderungen übernehmen"]
    execution = page.by_id("response-form")
    assert execution.find(lambda n: n.tag == "textarea")[0].attrs["name"] == "internal_note"
    assert not page.by_id("review").find(lambda n: n.tag == "button" and n.text().strip() == "Weiter")


@pytest.mark.parametrize("needed,direct,expected_method,model_label", [
    (None, 0, "delegate", False), (0, 0, "delegate", True), (1, 0, "inquire", True), (None, 1, "complete", True),
])
def test_model_method_is_automatically_prepared_with_optional_override_and_no_automatic_execution(client, monkeypatch, needed, direct, expected_method, model_label):
    result = AnalysisResult("Wartung", "normal", "", "Guten Tag, wir prüfen die Anfrage fachlich.", "LiteLLM + lokales RAG", "", bool(direct),
                            summary="Wartungstermin abstimmen.", internal_note="Wartungsumfang fachlich prüfen.", recommended_action="Support-Ticket",
                            inquiry_needed=None if needed is None else bool(needed), inquiry_text="Wann wurde die Anlage zuletzt gewartet?" if needed else "")
    monkeypatch.setattr("app.main.analyze", lambda *args: (result, [], "nicht erforderlich", "Keine Bestandsprüfung erforderlich"))
    response = client.post("/requests", data={"customer_name": "Muster GmbH", "customer_email": "kunde@example.org", "subject": "Wartungsanfrage",
                           "request_text": "Bitte prüfen Sie die Wartung unserer Anlage.", "intent": "analyze"}, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"].endswith("#resolution")
    url = response.headers["location"].split("#", 1)[0]
    page = Page(client.get(url).text)
    assert "Wartungstermin abstimmen." in page.by_id("review").text()
    assert "open" in page.by_id("resolution").attrs and "open" not in page.by_id("processing-adjustments").attrs
    radios = page.by_id("processing-form").find(lambda n: n.tag == "input" and n.attrs.get("type") == "radio")
    assert [node.attrs["value"] for node in radios if "checked" in node.attrs] == [expected_method]
    recommended = page.root.find(lambda n: "method-recommendation" in n.attrs.get("class", "").split())
    assert len(recommended) == 1
    assert recommended[0].text().strip() == ("LLM-Empfehlung" if model_label else "Vorschlag")
    assert recommended[0].parent.find(lambda n: n.tag == "input")[0].attrs["value"] == expected_method
    execution = page.by_id("response-form")
    assert execution.find(lambda n: n.attrs.get("name") == "processing_method")[0].attrs["value"] == expected_method
    with client.app.state.database.connect() as connection:
        assert connection.execute("SELECT processing_method FROM service_requests").fetchone()[0] == expected_method
        assert connection.execute("SELECT COUNT(*) FROM service_actions").fetchone()[0] == 0
    replacement = page.by_id("request").find(lambda n: n.tag == "form")[0]
    assert "confirm(" in replacement.attrs["onsubmit"]
    assert replacement.find(lambda n: n.tag == "input" and n.attrs.get("name") == "replace" and n.attrs.get("value") == "true")


@pytest.mark.parametrize("missing_summary", ["", "   "])
def test_legacy_llm_analysis_without_summary_does_not_present_original_text_as_generated_summary(client, missing_summary):
    url = create_request(client, analyze=True)
    request_id = int(url.rsplit("/", 1)[1])
    original = "Originale Kundenangaben ohne gespeicherte KI-Zusammenfassung."
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET analysis_mode='LiteLLM + lokales RAG', analysis_summary=?, request_text=? WHERE id=?", (missing_summary, original, request_id))
    page = Page(client.get(url).text)
    summary = page.by_id("review").find(lambda n: "request-summary" in n.attrs.get("class", "").split())
    assert len(summary) == 1
    assert summary[0].text() == "KI-Zusammenfassung fehlt. Anfrage erneut analysieren."
    assert original not in page.by_id("review").text()
    assert original in page.by_id("request").text()
    assert page.by_id("request").find(lambda n: n.tag == "form" and n.attrs.get("action") == url + "/analyze")


@pytest.mark.parametrize("method,field,value", [
    ("delegate", "internal_note", "Interne Wartungsaufgabe prüfen."),
    ("inquire", "response_text", "Wann fand die letzte Wartung statt?"),
    ("complete", "response_text", "Die Wartung wurde abgeschlossen."),
])
def test_saved_method_opens_only_its_relevant_execution_editor(client, method, field, value):
    url = create_request(client, analyze=True)
    request_id = int(url.rsplit("/", 1)[1])
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET inquiry_needed=1, internal_note=?, inquiry_text=?, response_text=? WHERE id=?", (
            "Interne Wartungsaufgabe prüfen.", "Wann fand die letzte Wartung statt?", "Die Wartung wurde abgeschlossen.", request_id,
        ))
    page = choose_processing(client, url, method, action_type="Wartungsauftrag")
    assert [node.attrs["id"] for node in stages(page) if "open" in node.attrs] == ["resolution"]
    assert not page.by_id("review").find(lambda n: n.tag == "textarea")
    form = page.by_id("response-form")
    assert form.attrs["action"] == url + "/review"
    editors = form.find(lambda n: n.tag == "textarea")
    assert len(editors) == 1 and editors[0].attrs["name"] == field and editors[0].text() == value
    hidden = {node.attrs["name"]: node.attrs["value"] for node in form.find(lambda n: n.tag == "input" and n.attrs.get("type") == "hidden")}
    assert hidden == {"category": "Wartung", "priority": "normal", "processing_method": method, "action_type": "Wartungsauftrag"}
    assert [node.attrs["value"] for node in form.find(lambda n: n.tag == "button" and n.attrs.get("name") == "intent")] == ["save", method]
    assert not page.root.find(lambda n: n.tag == "form" and any(a.tag == "form" for a in n.ancestors()))
    assert len(page.root.find(lambda n: n.attrs.get("name") == field and n.tag == "textarea")) == 1
    radios = page.by_id("processing-form").find(lambda n: n.tag == "input" and n.attrs.get("type") == "radio")
    assert [node.attrs["value"] for node in radios if "checked" in node.attrs] == [method]


def test_legacy_recommendation_can_be_overridden_without_losing_the_selection(client):
    url = create_request(client, analyze=True)
    request_id = int(url.rsplit("/", 1)[1])
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET category='Störung', recommended_action='Materialbestellung', inquiry_needed=0, processing_method='', selected_action='' WHERE id=?", (request_id,))
    first = Page(client.get(url).text)
    assert [node.attrs["value"] for node in first.by_id("forwarding-type").find(lambda n: n.tag == "option" and "selected" in n.attrs)] == ["Materialbestellung"]
    assert not first.root.find(lambda n: n.attrs.get("id") == "response-form")
    assert not first.by_id("resolution").find(lambda n: n.tag == "a" and n.text().strip() == "CSV herunterladen")
    choose_processing(client, url, "delegate", action_type="Vertriebsanfrage", category="Störung")
    page = choose_processing(client, url, "complete", action_type="Vertriebsanfrage", category="Wartung")
    options = page.by_id("forwarding-type").find(lambda n: n.tag == "option")
    assert len(options) == 4
    assert [node.attrs["value"] for node in options if "selected" in node.attrs] == ["Vertriebsanfrage"]
    assert page.by_id("response-form").find(lambda n: n.attrs.get("name") == "processing_method")[0].attrs["value"] == "complete"


def test_maintenance_follow_up_offers_csv_download(client):
    action_type = "Wartungsauftrag"
    url = create_request(client, analyze=True)
    choose_processing(client, url, "delegate", action_type=action_type)
    response = execute(client, url, "delegate", action_type=action_type)
    assert response.status_code == 200
    page = Page(response.text)
    downloads = page.by_id("actions").find(lambda n: n.tag == "a")
    assert len(downloads) == 1
    assert downloads[0].attrs["href"].endswith("/csv-download")
    assert downloads[0].text().strip() == "CSV herunterladen"
    assert not page.root.find(lambda n: n.tag == "a" and n.attrs.get("href", "").endswith("/erp-download"))


def test_support_ticket_offers_txt_download(client):
    url = create_request(client, analyze=True)
    choose_processing(client, url, "delegate", action_type="Support-Ticket")
    response = execute(client, url, "delegate", action_type="Support-Ticket")
    assert response.status_code == 200
    downloads = Page(response.text).by_id("actions").find(lambda n: n.tag == "a")
    assert len(downloads) == 1 and downloads[0].attrs["href"].endswith("/download")
    assert downloads[0].text().strip() == "TXT herunterladen"


@pytest.mark.parametrize("with_inquiry_history", [False, True])
def test_material_handoff_shows_only_one_direct_csv_download(client, with_inquiry_history):
    action_type, label = "Materialbestellung", "Materialbestellung"
    url = create_request(client, analyze=True)
    if with_inquiry_history:
        choose_processing(client, url, "inquire")
        assert execute(client, url, "inquire").status_code == 200
    page = choose_processing(client, url, "delegate", action_type=action_type)
    resolution = page.by_id("resolution")
    links = resolution.find(lambda n: n.tag == "a")
    assert len(links) == 1 and links[0].text().strip() == "CSV herunterladen"
    assert links[0].attrs["href"] == url + "/material-csv-download"
    assert [node.text().strip() for node in resolution.find(lambda n: n.tag == "strong" and n.text().strip() == label)] == [label]
    assert not resolution.find(lambda n: n.tag in {"textarea", "form", "button"})
    assert not resolution.find(lambda n: "inquiry-history" in n.attrs.get("class", "").split())
    assert not resolution.find(lambda n: n.tag == "a" and n.attrs.get("href") == "#review")
    assert "Entwurf speichern" not in resolution.text()
    assert "Weitergabe als Entwurf" not in resolution.text()
    assert "Auswahl ändern" not in resolution.text()
    assert "SAP" not in resolution.text()
    response = client.get(links[0].attrs["href"], follow_redirects=False)
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/csv")
    assert page.by_id("processing-form")


@pytest.mark.parametrize("action_type,can_reanalyze", [("Materialbestellung", True), ("Vertriebsanfrage", True), ("Support-Ticket", False)])
def test_prepared_csv_can_be_reanalyzed_with_confirmation_while_created_support_ticket_stays_locked(client, action_type, can_reanalyze):
    url = create_request(client, analyze=True)
    choose_processing(client, url, "delegate", action_type=action_type)
    if action_type == "Support-Ticket":
        assert execute(client, url, "delegate", action_type=action_type).status_code == 200
    page = Page(client.get(url).text)
    forms = page.by_id("request").find(lambda n: n.tag == "form" and n.attrs.get("action") == url + "/analyze")
    assert bool(forms) is can_reanalyze
    if can_reanalyze:
        assert len(forms) == 1 and "confirm(" in forms[0].attrs["onsubmit"]
        assert forms[0].find(lambda n: n.tag == "input" and n.attrs.get("name") == "replace")[0].attrs["value"] == "true"


@pytest.mark.parametrize("method,status", [("delegate", "Antwortentwurf"), ("", "Aktion erstellt")])
def test_legacy_purchase_handoff_without_saved_action_has_a_download(client, method, status):
    action_type = "Materialbestellung"
    url = create_request(client, analyze=True)
    request_id = int(url.rsplit("/", 1)[1])
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET processing_method=?, status=?, selected_action=? WHERE id=?", (method, status, action_type, request_id))
    page = Page(client.get(url).text)
    resolution = page.by_id("resolution")
    links = resolution.find(lambda n: n.tag == "a")
    assert len(links) == 1
    assert links[0].text().strip() == "CSV herunterladen"
    assert links[0].attrs["href"] == url + "/material-csv-download"
    assert not resolution.find(lambda n: n.tag in {"form", "textarea", "button"})


@pytest.mark.parametrize("with_inquiry_history", [False, True])
def test_sales_handoff_has_only_one_direct_csv_without_editors_or_extra_buttons(client, with_inquiry_history):
    url = create_request(client, analyze=True)
    if with_inquiry_history:
        choose_processing(client, url, "inquire")
        assert execute(client, url, "inquire").status_code == 200
    page = choose_processing(client, url, "delegate", action_type="Vertriebsanfrage")
    resolution = page.by_id("resolution")
    links = resolution.find(lambda n: n.tag == "a")
    assert len(links) == 1 and links[0].text().strip() == "CSV herunterladen"
    assert links[0].attrs["href"] == url + "/sales-csv-download"
    assert "Vertriebsanfrage" in resolution.text()
    assert "SAP" not in resolution.text() and "Vertriebsauftrag" not in resolution.text()
    assert not resolution.find(lambda n: n.tag in {"form", "textarea", "button"})
    assert not resolution.find(lambda n: "inquiry-history" in n.attrs.get("class", "").split())
    assert "Entwurf speichern" not in resolution.text()
    assert "Weitergabe als Entwurf" not in resolution.text()
    assert "Auswahl ändern" not in resolution.text()
    response = client.get(links[0].attrs["href"], follow_redirects=False)
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/csv")


@pytest.mark.parametrize("method,status", [("delegate", "Antwortentwurf"), ("", "Aktion erstellt")])
def test_legacy_sales_handoff_without_saved_action_has_a_direct_csv_download(client, method, status):
    url = create_request(client, analyze=True)
    request_id = int(url.rsplit("/", 1)[1])
    with client.app.state.database.connect() as connection:
        connection.execute("UPDATE service_requests SET processing_method=?, status=?, selected_action='Vertriebsanfrage' WHERE id=?", (method, status, request_id))
    page = Page(client.get(url).text)
    resolution = page.by_id("resolution")
    links = resolution.find(lambda n: n.tag == "a")
    assert len(links) == 1 and links[0].text().strip() == "CSV herunterladen"
    assert links[0].attrs["href"] == url + "/sales-csv-download"
    assert not resolution.find(lambda n: n.tag in {"form", "textarea", "button"})


def test_completion_shows_final_answer_readonly_and_explicit_send_separate(client):
    url = create_request(client, analyze=True)
    choose_processing(client, url, "complete", action_type="Materialbestellung")
    response = execute(client, url, "complete", action_type="Materialbestellung")
    assert response.status_code == 200
    page = Page(response.text)
    assert "Bearbeitung abgeschlossen" in page.root.text(visible=True)
    assert "Die Wartung wurde erfolgreich abgeschlossen." in page.by_id("resolution").text(visible=True)
    assert not page.root.find(lambda n: n.tag == "textarea")
    assert not page.root.find(lambda n: n.attrs.get("id") in {"processing-form", "response-form"})
    send = page.by_id("resolution").find(lambda n: n.tag == "form" and n.attrs.get("action", "").endswith("/send"))
    assert len(send) == 1 and send[0].find(lambda n: n.tag == "button")[0].text().strip() == "Jetzt versenden"
    assert "Antwort noch nicht versendet" in page.by_id("resolution").text(visible=True)


def test_material_handoff_stays_a_csv_download_after_request_completion(client):
    action_type = "Materialbestellung"
    created = client.post("/requests", data={
        "customer_name": "Muster GmbH", "customer_email": "kunde@example.org", "subject": "Ersatzteil PN-001",
        "request_text": "Bitte zwei Sätze Ersatzteil Artikelnummer PN-001 bestellen.", "intent": "analyze",
    }, follow_redirects=False)
    assert created.status_code == 303
    url = created.headers["location"].split("#", 1)[0]
    choose_processing(client, url, "delegate", action_type=action_type, category="Ersatzteil")
    choose_processing(client, url, "complete", action_type=action_type, category="Ersatzteil")
    completed = execute(client, url, "complete", category="Ersatzteil", action_type=action_type)
    assert completed.status_code == 200
    page = Page(completed.text)
    history_links = page.by_id("actions").find(lambda n: n.tag == "a")
    assert len(history_links) == 1 and history_links[0].text().strip() == "CSV herunterladen"
    assert history_links[0].attrs["href"].startswith(url + "/actions/")
    assert history_links[0].attrs["href"].endswith("/csv-download")
    download = client.get(history_links[0].attrs["href"])
    assert download.status_code == 200 and download.headers["content-type"].startswith("text/csv")


@pytest.mark.parametrize("action_type,order_key,partner_key", [
    ("Materialbestellung", "purchase_order", "vendor_code"), ("Vertriebsanfrage", "sales_order", "customer_code"),
])
def test_legacy_erp_order_history_is_shown_as_csv_after_request_completion(client, action_type, order_key, partner_key):
    url = create_request(client, analyze=True)
    request_id = int(url.rsplit("/", 1)[1])
    payload = {"customer": "Muster GmbH", "recipient": "kunde@example.org", "subject": "Interne Vertriebsanfrage",
               "body": "Kundenbedarf fachlich prüfen.", "category": "Anfrage", "priority": "normal",
               order_key: {partner_key: "PARTNER-ALT", "lines": [{"item_code": "PN-001", "quantity": 1}]}}
    with client.app.state.database.connect() as connection:
        action_id = connection.execute("INSERT INTO service_actions(service_request_id,action_type,status,payload,created_at) VALUES (?,?,?,?,?)",
                                       (request_id, action_type, "Entwurf", json.dumps(payload), "2026-10-21T10:00:00+00:00")).lastrowid
    choose_processing(client, url, "complete", action_type=action_type)
    completed = execute(client, url, "complete", action_type=action_type)
    assert completed.status_code == 200
    links = Page(completed.text).by_id("actions").find(lambda n: n.tag == "a")
    assert len(links) == 1 and links[0].text().strip() == "CSV herunterladen"
    assert links[0].attrs["href"] == f"{url}/actions/{action_id}/csv-download"
    response = client.get(links[0].attrs["href"], follow_redirects=False)
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/csv")


def test_customer_clarification_preserves_history_and_has_separate_reply_and_analyze_form(client):
    url = create_request(client, analyze=True)
    choose_processing(client, url, "inquire")
    response = execute(client, url, "inquire")
    assert response.status_code == 200
    page = Page(response.text)
    assert "Rückfrage offen" in page.by_id("current-status").text()
    assert "E-Mail herunterladen" in page.by_id("resolution").text(visible=True)
    assert page.root.find(lambda n: "inquiry-question" in n.attrs.get("class", "").split())[0].text() == "Wann wurde die Anlage zuletzt gewartet?"
    execution = page.by_id("response-form")
    assert execution.find(lambda n: n.tag == "textarea")[0].text() == "Wann wurde die Anlage zuletzt gewartet?"
    reply = page.by_id("resolution").find(lambda n: n.tag == "form" and n.attrs.get("action") == url + "/customer-reply")
    assert len(reply) == 1 and not any(node.tag == "form" for node in reply[0].ancestors())
    assert "data-analysis-form" in reply[0].attrs
    assert reply[0].find(lambda n: n.tag == "input" and n.attrs.get("name") == "intent")[0].attrs["value"] == "analyze"
    assert "Antwort übernehmen und analysieren" in reply[0].text()
    changed = choose_processing(client, url, "delegate")
    assert changed.by_id("response-form").find(lambda n: n.tag == "textarea")[0].attrs["name"] == "internal_note"
    assert changed.root.find(lambda n: n.tag == "form" and n.attrs.get("action") == url + "/customer-reply")
    assert changed.root.find(lambda n: "inquiry-question" in n.attrs.get("class", "").split())[0].text() == "Wann wurde die Anlage zuletzt gewartet?"
    assert not changed.root.find(lambda n: n.tag == "form" and any(a.tag == "form" for a in n.ancestors()))


def test_inquiry_without_smtp_has_download_and_no_disabled_send_button(client):
    with TestClient(create_app(replace(client.app.state.settings, smtp_host=""))) as offline:
        url = create_request(offline, analyze=True)
        choose_processing(offline, url, "inquire")
        response = execute(offline, url, "inquire")
        page = Page(response.text)
    assert "E-Mail herunterladen" in page.by_id("resolution").text()
    assert not page.root.find(lambda n: n.tag == "form" and n.attrs.get("action", "").endswith("/send"))
    assert not page.root.find(lambda n: n.tag == "button" and "disabled" in n.attrs)


@pytest.mark.parametrize("reply", ["   ", "x" * 20001])
def test_invalid_customer_reply_stays_in_open_html_form_with_accessible_feedback(client, reply):
    url = create_request(client, analyze=True)
    choose_processing(client, url, "inquire")
    assert execute(client, url, "inquire").status_code == 200
    response = client.post(url + "/customer-reply", data={"customer_reply": reply, "intent": "analyze"})
    assert response.status_code == 422 and response.headers["content-type"].startswith("text/html")
    page = Page(response.text)
    assert "open" in page.by_id("resolution").attrs
    textarea = page.root.find(lambda n: n.tag == "textarea" and n.attrs.get("name") == "customer_reply")[0]
    assert textarea.text() == reply
    assert textarea.attrs["minlength"] == "1" and textarea.attrs["maxlength"] == "20000"
    assert textarea.attrs["aria-invalid"] == "true" and "autofocus" in textarea.attrs
    assert "customer-reply-error" in textarea.attrs["aria-describedby"].split()
    assert page.by_id("customer-reply-error").attrs["role"] == "alert"
    assert not page.root.find(lambda n: n.tag == "form" and any(a.tag == "form" for a in n.ancestors()))


def test_short_customer_reply_is_reanalyzed_and_stale_retry_preserves_its_text(client):
    url = create_request(client, analyze=True)
    choose_processing(client, url, "inquire")
    assert execute(client, url, "inquire").status_code == 200
    response = client.post(url + "/customer-reply", data={"customer_reply": "nein", "intent": "analyze"}, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"].endswith("#resolution")
    refreshed = Page(client.get(url).text)
    assert "In Bearbeitung" in refreshed.by_id("current-status").text()
    assert "open" in refreshed.by_id("resolution").attrs
    assert refreshed.by_id("response-form").find(lambda n: n.tag == "textarea")[0].attrs["name"] == "internal_note"
    assert "open" not in refreshed.by_id("processing-adjustments").attrs
    stale = client.post(url + "/customer-reply", data={"customer_reply": "nein", "intent": "analyze"})
    assert stale.status_code == 409 and stale.headers["content-type"].startswith("text/html")
    page = Page(stale.text)
    assert "open" in page.by_id("resolution").attrs
    readonly = page.by_id("resolution").find(lambda n: n.tag == "textarea" and "readonly" in n.attrs)[0]
    assert readonly.text() == "nein" and "autofocus" in readonly.attrs
    assert not page.root.find(lambda n: n.tag == "form" and n.attrs.get("action", "").endswith("/customer-reply"))


def test_list_keeps_current_statuses_and_expands_only_applied_extra_filters(client):
    page = Page(client.get("/intern").text)
    options = page.root.find(lambda n: n.tag == "details" and "filter-options" in n.attrs.get("class", "").split())[0]
    assert "open" not in options.attrs
    assert "Suche" in page.root.text(visible=True)
    status = page.root.find(lambda n: n.tag == "select" and n.attrs.get("name") == "status")[0]
    assert [(node.attrs["value"], node.text().strip()) for node in status.find(lambda n: n.tag == "option")] == [
        ("", "Alle Status"), ("open", "Offen"), ("Erfasst", "Erfasst"), ("Antwortentwurf", "In Bearbeitung"),
        ("Rückfrage offen", "Rückfrage offen"), ("Aktion erstellt", "Weitergabe vorbereitet"), ("Gelöst", "Gelöst"),
    ]
    filtered = Page(client.get("/intern?priority=hoch&sort=customer").text)
    extra = filtered.root.find(lambda n: n.tag == "details" and "filter-options" in n.attrs.get("class", "").split())[0]
    assert "open" in extra.attrs
    assert [node.attrs["value"] for node in extra.find(lambda n: n.tag == "option" and "selected" in n.attrs)] == ["hoch", "customer"]


@pytest.mark.parametrize("legacy_path", ["/erp-order", "/erp-order/download"])
@pytest.mark.parametrize("action_type,download_path", [
    ("Materialbestellung", "/material-csv-download"), ("Vertriebsanfrage", "/sales-csv-download"),
])
def test_former_erp_screen_redirects_directly_to_csv_without_collecting_more_data(client, legacy_path, action_type, download_path):
    url = create_request(client, analyze=True)
    choose_processing(client, url, "delegate", action_type=action_type)
    redirect = client.get(url + legacy_path, follow_redirects=False)
    assert redirect.status_code == 303
    assert redirect.headers["location"] == url + download_path
    downloaded = client.get(redirect.headers["location"], follow_redirects=False)
    assert downloaded.status_code == 200
    assert downloaded.headers["content-type"].startswith("text/csv")
    assert downloaded.headers["content-disposition"].endswith('.csv"')
    assert not downloaded.content.lstrip().startswith(b"<!doctype html>")
