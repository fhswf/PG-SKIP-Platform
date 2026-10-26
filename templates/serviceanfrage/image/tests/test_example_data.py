from pathlib import Path

from openpyxl import load_workbook
import pytest

from app.extraction import extract_text
from app.intelligence import lookup_inventory, parse_inventory, retrieve_context


EXAMPLE = Path(__file__).resolve().parents[2] / "testdata" / "Beispiel 1"
STOCK_FILE = EXAMPLE / "Ersatzteilbestand_Spannvorrichtung.xlsx"
OFFER_EXAMPLE = EXAMPLE.parents[2] / "angebotsprozess" / "testdata" / "Beispiel 1"


def read_stock():
    return parse_inventory(extract_text(STOCK_FILE), STOCK_FILE.name)


def test_example_inventory_is_importable_and_contains_five_real_catalog_articles():
    items = read_stock()
    assert {item["sku"]: (item["stock"], item["unit"]) for item in items} == {
        "GP-001": (3, "STK"),
        "SP-001": (6, "STK"),
        "PN-001": (0, "SATZ"),
        "DR-001": (4, "STK"),
        "BF-001": (5, "SATZ"),
    }
    assert len(items) == 5
    assert all(item["source_name"] == STOCK_FILE.name for item in items)


def test_example_inventory_preserves_offer_article_ids_names_and_units():
    source = OFFER_EXAMPLE / "Intern" / "Materialliste_Sondermaschinenbau.xlsx"
    if not source.is_file():
        pytest.skip("Originaler Angebotsprozess liegt in diesem Einzel-Checkout nicht vor.")
    workbook = load_workbook(source, read_only=True, data_only=True)
    try:
        rows = workbook["Artikel"].iter_rows(values_only=True)
        header = next(rows)
        articles = [dict(zip(header, row)) for row in rows if row[0]]
    finally:
        workbook.close()
    assert {item["sku"]: (item["description"], item["unit"]) for item in read_stock()} == {
        article["artikel_id"]: (article["bezeichnung"], article["einheit_code"])
        for article in articles
    }


@pytest.mark.parametrize("sku, expected_status", [("SP-001", "verfügbar"), ("PN-001", "nicht verfügbar")])
def test_example_stock_covers_available_and_zero_stock_requests(sku, expected_status):
    status, detail = lookup_inventory(sku, read_stock())
    assert status == expected_status
    assert sku in detail


@pytest.mark.parametrize(
    "filename, required_fact",
    [
        ("01_Produkt_und_Lieferumfang_Spannvorrichtung.docx", "1.000 N Spannkraft bei 6 bar"),
        ("02_Stoerung_und_Rueckfragen_Spannvorrichtung.docx", "noch keine bestätigte Fehlerursache"),
        ("03_Ersatzteile_und_Artikelzuordnung_Spannvorrichtung.docx", "PN-001 – Pneumatikset für 2 Spannmodule (SATZ)"),
        ("04_Servicebearbeitung_und_Uebergabe_Spannvorrichtung.docx", "Bis zur Klärung bleibt die Anfrage offen"),
    ],
)
def test_example_knowledge_documents_are_readable_and_identify_fictional_scope(filename, required_fact):
    text = extract_text(EXAMPLE / "Wissensbasis" / filename)
    assert required_fact in text
    assert "BG-SPANN-001" in text
    assert "Fiktive Wissensbasis" in text
    assert "Technische_Spezifikation_Spannvorrichtung.xlsx" in text
    assert "15.12.2026" in text


def test_example_knowledge_retrieval_finds_fault_intake_guidance():
    documents = [
        {"id": index, "original_name": path.name, "extracted_text": extract_text(path)}
        for index, path in enumerate(sorted((EXAMPLE / "Wissensbasis").glob("*.docx")), start=1)
    ]
    matches = retrieve_context(
        "Störung: Ein Spannmodul spannt nicht zuverlässig. Welche Rückfragen zum Druck und betroffenen Modul fehlen?",
        documents,
    )
    assert any(match["name"].startswith("02_Stoerung_") for match in matches)
