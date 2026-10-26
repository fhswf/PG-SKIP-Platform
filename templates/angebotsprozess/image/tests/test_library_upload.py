"""One library upload accepts mixed files without partially saving a failed batch."""
from html.parser import HTMLParser
from io import BytesIO

from openpyxl import Workbook
import pytest

from app.catalog.imports import library_state, load_datasets
from test_structured_import import CALCULATION, MATERIAL, changed, client


def upload(client, documents, *, owner="alice", **options):
    return client.post(
        "/internal-documents",
        data=options,
        headers={"X-User": owner},
        files=[("files", (name, content)) for name, content in documents],
        follow_redirects=False,
    )


def stored_files(client):
    return sorted(path.name for path in (client.app.state.settings.data_dir / "internal").iterdir())


def test_unified_upload_imports_structured_pair_and_reference_together(client):
    response = upload(client, [
        (MATERIAL.name, MATERIAL.read_bytes()),
        ("Richtlinie.txt", b"Preise vor der Freigabe pruefen."),
        (CALCULATION.name, CALCULATION.read_bytes()),
    ])
    assert response.status_code == 303
    assert response.headers["location"] == "/internal-documents"
    with client.app.state.database.connect() as connection:
        assert library_state(connection, "alice")["ready"]
        assert connection.execute("SELECT COUNT(*) FROM internal_documents").fetchone()[0] == 3
        assert connection.execute("SELECT COUNT(*) FROM structured_imports").fetchone()[0] == 2
        reference = connection.execute(
            "SELECT * FROM internal_documents WHERE original_name='Richtlinie.txt'"
        ).fetchone()
        assert reference["document_type"] == "Referenzdokument"
        assert "Freigabe" in reference["extracted_text"]
    assert len(stored_files(client)) == 3


def test_invalid_mixed_batch_does_not_save_any_documents(client):
    response = upload(client, [
        ("Richtlinie.txt", b"Interne Referenzunterlage."),
        (MATERIAL.name, MATERIAL.read_bytes()),
        ("broken.xlsx", b"not an Excel workbook"),
    ])
    assert response.status_code == 422
    with client.app.state.database.connect() as connection:
        for table in ("internal_documents", "structured_imports"):
            assert connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    assert stored_files(client) == []
    assert '<input' in response.text
    assert 'name="files"' in response.text


def test_failed_mixed_replacement_preserves_existing_pair_and_files(client):
    pair = [(MATERIAL.name, MATERIAL.read_bytes()), (CALCULATION.name, CALCULATION.read_bytes())]
    assert upload(client, pair).status_code == 303
    previous_files = stored_files(client)
    invalid_calculation = changed(
        CALCULATION, lambda workbook: setattr(workbook["Aufwandsstandards"]["B2"], "value", "UNKNOWN")
    )
    response = upload(client, [
        ("New reference.txt", b"Must not be saved."),
        ("Changed.xlsx", invalid_calculation),
    ], replace="true")
    assert response.status_code == 422
    with client.app.state.database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM internal_documents").fetchone()[0] == 2
        assert load_datasets(connection, "alice")["KALKULATION"].tables["Aufwandsstandards"][0]["baugruppe_id"] == "BG-SPANN-001"
    assert stored_files(client) == previous_files


def test_unversioned_csv_price_list_is_not_imported_as_calculation_data(client):
    content = "Artikelnummer;Bezeichnung;Einzelpreis;Währung;Einheit\nGP-001;Grundplatte;150,50;EUR;STK\n".encode("utf-8")
    response = upload(client, [("Preise.csv", content)])
    assert response.status_code == 422
    assert "angebot_kalkulation 1.0.0" in response.text
    with client.app.state.database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM internal_documents").fetchone()[0] == 0
        assert not load_datasets(connection, "alice")
    assert stored_files(client) == []


def test_unversioned_hour_table_is_not_imported_as_calculation_data(client):
    content = "Code;Fachbereich;Einheit;Satz netto\nSTD-MECH;Konstruktion;EUR/h;92,00\n".encode("utf-8")
    assert upload(client, [("Saetze.csv", content)]).status_code == 422
    with client.app.state.database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM internal_documents").fetchone()[0] == 0
        assert not load_datasets(connection, "alice")


def test_unversioned_assembly_list_requires_explicit_reference_selection(client):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Baugruppe", "Mat.-Nr.", "Material / Bezeichnung", "Einheit", "Richtmenge", "Einzelpreis netto", "Status", "Hinweis"])
    sheet.append(["Grundgestell", "RM-1", "Profil", "m", 5, 15.9, "Richtwert", "Prüfen"])
    content = BytesIO()
    workbook.save(content)
    workbook.close()
    assert upload(client, [("Baugruppen.xlsx", content.getvalue())]).status_code == 422
    assert stored_files(client) == []
    assert upload(client, [("Baugruppen.xlsx", content.getvalue())], document_type="Referenzdokument").status_code == 303
    with client.app.state.database.connect() as connection:
        document = connection.execute("SELECT * FROM internal_documents").fetchone()
        assert document["document_type"] == "Referenzdokument"
        assert "Grundgestell" in document["extracted_text"]
        assert not load_datasets(connection, "alice")


def test_automatic_plain_text_remains_reference_document(client):
    assert upload(client, [("Hinweise.txt", b"Die Dokumentation wird auf Deutsch erstellt.")]).status_code == 303
    with client.app.state.database.connect() as connection:
        document = connection.execute("SELECT * FROM internal_documents").fetchone()
        assert document["document_type"] == "Referenzdokument"
        assert "Deutsch" in document["extracted_text"]
        assert not load_datasets(connection, "alice")


def test_explicit_reference_csv_does_not_import_calculation_data(client):
    content = "Artikelnummer;Bezeichnung;Einzelpreis;Währung;Einheit\nA-1;Muster;10;EUR;STK\n".encode("utf-8")
    assert upload(client, [("Nur als Referenz.csv", content)], document_type="Referenzdokument").status_code == 303
    with client.app.state.database.connect() as connection:
        assert connection.execute("SELECT document_type FROM internal_documents").fetchone()[0] == "Referenzdokument"
        assert not load_datasets(connection, "alice")


@pytest.mark.parametrize("document_type", ["Preisliste", "Stundensätze", "Baugruppenliste"])
def test_old_calculation_document_types_are_rejected(client, document_type):
    content = b"Code;Fachbereich;Einheit;Satz netto\nRISK;Risiko;%;5\n"
    response = upload(client, [("Ungueltig.csv", content)], document_type=document_type)
    assert response.status_code == 422
    with client.app.state.database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM internal_documents").fetchone()[0] == 0
        assert not load_datasets(connection, "alice")
    assert stored_files(client) == []


def test_failed_upload_preserves_type_and_replace_option(client):
    response = upload(client, [("Ungueltig.xlsx", b"not a readable Excel workbook")],
                      document_type="Referenzdokument", replace="true")
    assert response.status_code == 422
    markup = LibraryMarkup(response.text)
    replace = next(element for element in markup.elements if element['attrs'].get('name') == 'replace')
    assert 'checked' in replace['attrs']
    assert any(element['tag'] == 'details' and 'open' in element['attrs'] for element in replace['ancestors'])
    assert '<option selected>Referenzdokument</option>' in response.text


@pytest.mark.parametrize("document_type", ["Automatisch", "Referenzdokument"])
@pytest.mark.parametrize("damage", ["missing_metadata", "wrong_version"])
def test_damaged_current_schema_cannot_bypass_validation_as_reference(client, document_type, damage):
    def edit(workbook):
        if damage == "missing_metadata":
            workbook.remove(workbook["Metadaten"])
        else:
            workbook["Metadaten"]["B2"] = "invalid-version"

    response = upload(client, [("Beschaedigt.xlsx", changed(MATERIAL, edit))], document_type=document_type)
    assert response.status_code == 422
    assert stored_files(client) == []
    with client.app.state.database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM internal_documents").fetchone()[0] == 0


def test_versioned_workbook_can_be_explicitly_stored_only_as_reference(client):
    assert upload(client, [(MATERIAL.name, MATERIAL.read_bytes())], document_type="Referenzdokument").status_code == 303
    with client.app.state.database.connect() as connection:
        assert connection.execute("SELECT document_type FROM internal_documents").fetchone()[0] == "Referenzdokument"
        assert not load_datasets(connection, "alice")


def test_empty_and_unsupported_uploads_return_actionable_library_page(client):
    empty = client.post('/internal-documents', data={'document_type': 'Automatisch'})
    assert empty.status_code == 422
    assert 'Dateien auswählen' in empty.text
    unsupported = upload(client, [('programm.exe', b'not a document')])
    assert unsupported.status_code == 422
    assert 'Nicht unterstützter Dateityp' in unsupported.text
    assert stored_files(client) == []


def test_structured_replacement_is_scoped_to_current_owner(client):
    pair = [(MATERIAL.name, MATERIAL.read_bytes()), (CALCULATION.name, CALCULATION.read_bytes())]
    assert upload(client, pair, owner="bob").status_code == 303
    assert upload(client, pair).status_code == 303
    with client.app.state.database.connect() as connection:
        bob_before = [tuple(row) for row in connection.execute("SELECT id,stored_name,sha256 FROM internal_documents WHERE owner='bob' ORDER BY id")]
        alice_material = next(doc_id for doc_id, data in library_state(connection, "alice")["documents"].items() if data["dataset"].data_type == "MATERIAL")
    new_material = changed(MATERIAL, lambda workbook: setattr(workbook["Materialpreise"]["D2"], "value", 175))
    assert upload(client, [("Neue Materialpreise.xlsx", new_material)], replace="true").status_code == 303
    with client.app.state.database.connect() as connection:
        assert load_datasets(connection, "alice")["MATERIAL"].tables["Materialpreise"][0]["preis_netto"] == "175"
        assert load_datasets(connection, "bob")["MATERIAL"].tables["Materialpreise"][0]["preis_netto"] == "150"
        assert connection.execute("SELECT id FROM internal_documents WHERE id=?", (alice_material,)).fetchone() is None
        assert [tuple(row) for row in connection.execute("SELECT id,stored_name,sha256 FROM internal_documents WHERE owner='bob' ORDER BY id")] == bob_before
        assert library_state(connection, "alice")["ready"]
        assert library_state(connection, "bob")["ready"]
    assert len(stored_files(client)) == 4


def test_legacy_single_file_field_remains_supported(client):
    response = client.post(
        "/internal-documents",
        files={"file": ("Alt.txt", b"Interne Referenzunterlage")},
        follow_redirects=False,
    )
    assert response.status_code == 303
    with client.app.state.database.connect() as connection:
        assert connection.execute("SELECT original_name FROM internal_documents").fetchone()[0] == "Alt.txt"


class LibraryMarkup(HTMLParser):
    """Record controls and their enclosing disclosures without a browser dependency."""

    def __init__(self, markup):
        super().__init__()
        self.stack = []
        self.elements = []
        self.text = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        element = {"tag": tag, "attrs": dict(attrs), "ancestors": tuple(self.stack)}
        self.elements.append(element)
        if tag not in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}:
            self.stack.append(element)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index]["tag"] == tag:
                del self.stack[index:]
                break

    def handle_data(self, text):
        if text.strip():
            self.text.append((text.strip(), tuple(self.stack)))


def test_library_has_one_multiple_file_upload_and_collapsed_advanced_options(client):
    markup = LibraryMarkup(client.get("/internal-documents").text)
    file_inputs = [element for element in markup.elements if element["tag"] == "input" and element["attrs"].get("type") == "file"]
    assert len(file_inputs) == 1
    assert file_inputs[0]["attrs"]["name"] == "files"
    assert "multiple" in file_inputs[0]["attrs"]
    form = next(element for element in file_inputs[0]["ancestors"] if element["tag"] == "form")
    assert form["attrs"]["action"] == "/internal-documents"
    assert form["attrs"]["method"].lower() == "post"
    for name in ("replace", "document_type"):
        control = next(element for element in markup.elements if element["attrs"].get("name") == name)
        disclosures = [element for element in control["ancestors"] if element["tag"] == "details"]
        assert disclosures and all("open" not in element["attrs"] for element in disclosures)


def test_library_shows_compact_file_summary_with_data_access(client):
    assert upload(client, [(MATERIAL.name, MATERIAL.read_bytes())]).status_code == 303
    markup = LibraryMarkup(client.get("/internal-documents").text)
    text = " ".join(text for text, _ in markup.text)
    assert "Materialkatalog · 5 Artikel · 1 Baugruppe" in text
    assert "Importdetails" not in text
    assert "Artikelmerkmale" not in text
    data_link = next(element for element in markup.elements if element["tag"] == "a" and element["attrs"].get("href", "").endswith("/data"))
    assert client.get(data_link["attrs"]["href"]).status_code == 200
