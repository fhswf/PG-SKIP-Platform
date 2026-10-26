from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.extraction import extract_text
from app.intelligence import parse_inventory
from app.main import create_app


EXAMPLE = Path(__file__).resolve().parents[2] / "testdata" / "Beispiel 1"
SAP_FILE = EXAMPLE / "SAP_Einkaufsstammdaten_Spannvorrichtung.xlsx"
PURCHASE_FIELDS = ("sap_item_code", "supplier_code", "warehouse_code", "purchase_price", "currency", "purchase_unit")
SALES_FIELDS = ("sales_price", "sales_unit")


@pytest.mark.parametrize(
    "extra_headers",
    [
        "SAPArtikelnummer | Lieferantennummer | Lagercode | Einkaufspreis | Währung | Bestelleinheit",
        "SAPItemCode | CardCode | WarehouseCode | UnitPrice | Currency | PurchaseUnit",
    ],
)
def test_optional_sap_columns_preserve_codes_and_exact_decimal_price(extra_headers):
    items = parse_inventory(
        f"Artikelnummer | Bezeichnung | Bestand | Einheit | {extra_headers}\n"
        "pn-001 | Pneumatikset | 0 | SATZ | Sap-Pn-001 | Supplier-A | 01 | 90,25 | eur | SATZ",
        "sap.xlsx",
    )
    assert len(items) == 1
    assert items[0] == {
        "sku": "PN-001", "description": "Pneumatikset", "stock": 0.0, "unit": "SATZ", "source_name": "sap.xlsx",
        "sap_item_code": "Sap-Pn-001", "supplier_code": "Supplier-A", "warehouse_code": "01",
        "purchase_price": "90.25", "currency": "EUR", "purchase_unit": "SATZ",
    }


def test_stock_only_file_does_not_invent_sap_master_data():
    item = parse_inventory("Artikelnummer | Bezeichnung | Bestand\nPN-001 | Pneumatikset | 0", "stock.csv")[0]
    assert not set(PURCHASE_FIELDS + SALES_FIELDS) & item.keys()


def test_empty_optional_values_stay_empty_instead_of_becoming_defaults():
    item = parse_inventory(
        "Artikelnummer | Bezeichnung | Bestand | SAPItemCode | CardCode | WarehouseCode | UnitPrice | Currency | PurchaseUnit\n"
        "PN-001 | Pneumatikset | 0 | | | | | | ", "stock.csv",
    )[0]
    assert all(item[field] == "" for field in PURCHASE_FIELDS)


@pytest.mark.parametrize("extra_headers", ["Verkaufspreis | Verkaufseinheit", "SalesPrice | SalesUnit"])
def test_sales_master_values_have_distinct_fields_and_never_use_purchase_price(extra_headers):
    items = parse_inventory(
        f"Artikelnummer | Bezeichnung | Bestand | Einkaufspreis | {extra_headers}\n"
        "PN-001 | Pneumatikset | 0 | 90 | 108,50 | SATZ", "sales.csv",
    )
    assert items[0]["purchase_price"] == "90"
    assert items[0]["sales_price"] == "108.50"
    assert items[0]["sales_unit"] == "SATZ"
    purchase_only = parse_inventory(
        "Artikelnummer | Bezeichnung | Bestand | Einkaufspreis\nPN-001 | Set | 0 | 90", "purchase.csv",
    )[0]
    assert not set(SALES_FIELDS) & purchase_only.keys()


def test_empty_sales_fields_remain_empty():
    item = parse_inventory(
        "Artikelnummer | Bezeichnung | Bestand | Verkaufspreis | Verkaufseinheit\nPN-001 | Set | 0 | | ", "sales.csv",
    )[0]
    assert item["sales_price"] == item["sales_unit"] == ""


@pytest.mark.parametrize("price", ["-1", "nan", "NaN", "inf", "1e3", "1.234,50", "90 EUR", "unbekannt"])
def test_invalid_nonempty_purchase_prices_are_rejected(price):
    with pytest.raises(ValueError, match="Einkaufspreis"):
        parse_inventory(f"Artikelnummer | Bezeichnung | Bestand | Einkaufspreis\nPN-001 | Set | 0 | {price}", "stock.csv")


@pytest.mark.parametrize("price", ["-1", "nan", "inf", "1e3", "1.234,50", "108 EUR"])
def test_invalid_nonempty_sales_prices_are_rejected(price):
    with pytest.raises(ValueError, match="Verkaufspreis"):
        parse_inventory(f"Artikelnummer | Bezeichnung | Bestand | Verkaufspreis\nPN-001 | Set | 0 | {price}", "stock.csv")


@pytest.mark.parametrize("currency", ["€", "EURO", "E1R", "EU"])
def test_invalid_nonempty_currency_codes_are_rejected(currency):
    with pytest.raises(ValueError, match="Währung"):
        parse_inventory(f"Artikelnummer | Bezeichnung | Bestand | Währung\nPN-001 | Set | 0 | {currency}", "stock.csv")


def test_sap_example_matches_the_existing_five_stock_articles_and_known_example_prices():
    previous = parse_inventory(extract_text(EXAMPLE / "Ersatzteilbestand_Spannvorrichtung.xlsx"), "previous.xlsx")
    items = parse_inventory(extract_text(SAP_FILE), SAP_FILE.name)
    assert len(items) == 5
    assert {item["sku"]: (item["description"], item["stock"], item["unit"]) for item in items} == {
        item["sku"]: (item["description"], item["stock"], item["unit"]) for item in previous
    }
    assert {item["sku"]: item["purchase_price"] for item in items} == {
        "GP-001": "150", "SP-001": "120", "PN-001": "90", "DR-001": "60", "BF-001": "40",
    }
    assert all(item["sap_item_code"] == item["sku"] for item in items)
    assert all(item["supplier_code"] == "L-001" and item["warehouse_code"] == "01" and item["currency"] == "EUR" for item in items)
    assert all(item["purchase_unit"] == item["unit"] for item in items)
    assert {item["sku"]: item["sales_price"] for item in items} == {
        "GP-001": "180", "SP-001": "144", "PN-001": "108", "DR-001": "72", "BF-001": "48",
    }
    assert all(item["sales_unit"] == item["unit"] for item in items)
    assert "fiktiver Platzhalter" in extract_text(SAP_FILE)
    assert "FIKTIVE Testwerte" in extract_text(SAP_FILE)


@pytest.fixture
def client(tmp_path):
    settings = Settings(tmp_path, tmp_path / "test.db", 1024 * 1024, "alice", "http://unused", "", "chat-model")
    with TestClient(create_app(settings)) as instance:
        yield instance


def test_sap_excel_import_stores_master_fields_and_stock_only_reimport_preserves_them(client):
    result = client.post("/inventory/import", files={"file": (SAP_FILE.name, SAP_FILE.read_bytes())}, follow_redirects=False)
    assert result.status_code == 303
    with client.app.state.database.connect() as connection:
        item = dict(connection.execute("SELECT * FROM inventory_items WHERE owner='alice' AND sku='PN-001'").fetchone())
    assert (item["sap_item_code"], item["supplier_code"], item["warehouse_code"], item["purchase_price"], item["currency"], item["purchase_unit"]) == ("PN-001", "L-001", "01", "90", "EUR", "SATZ")
    assert (item["sales_price"], item["sales_unit"]) == ("108", "SATZ")

    result = client.post("/inventory/import", files={"file": ("stock.csv", b"Artikelnummer,Bezeichnung,Bestand,Einheit\nPN-001,Pneumatikset,2,SATZ\n")}, follow_redirects=False)
    assert result.status_code == 303
    with client.app.state.database.connect() as connection:
        refreshed = dict(connection.execute("SELECT * FROM inventory_items WHERE id=?", (item["id"],)).fetchone())
    assert refreshed["stock"] == 2
    assert {field: refreshed[field] for field in PURCHASE_FIELDS + SALES_FIELDS} == {field: item[field] for field in PURCHASE_FIELDS + SALES_FIELDS}


def test_invalid_purchase_import_is_rejected_without_partially_updating_inventory(client):
    invalid = b"Artikelnummer,Bezeichnung,Bestand,Einheit,Einkaufspreis\nP-1,Dichtung,4,STK,25\nP-2,Ventil,2,STK,nan\n"
    response = client.post("/inventory/import", files={"file": ("invalid.csv", invalid)})
    assert response.status_code == 422
    with client.app.state.database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM inventory_items").fetchone()[0] == 0


def test_invalid_sales_import_is_rejected_without_changing_existing_master_values(client):
    client.post("/inventory/import", files={"file": (SAP_FILE.name, SAP_FILE.read_bytes())})
    with client.app.state.database.connect() as connection:
        before = [dict(row) for row in connection.execute("SELECT * FROM inventory_items ORDER BY id")]
    invalid = b"Artikelnummer,Bezeichnung,Bestand,Einheit,Verkaufspreis\nPN-001,Pneumatikset,3,SATZ,-1\n"
    assert client.post("/inventory/import", files={"file": ("invalid.csv", invalid)}).status_code == 422
    with client.app.state.database.connect() as connection:
        assert [dict(row) for row in connection.execute("SELECT * FROM inventory_items ORDER BY id")] == before


def test_explicit_empty_columns_clear_selected_master_values_and_omitted_columns_preserve_others(client):
    client.post("/inventory/import", files={"file": (SAP_FILE.name, SAP_FILE.read_bytes())})
    cleared = b"Artikelnummer,Bezeichnung,Bestand,Einheit,Verkaufspreis,Verkaufseinheit\nPN-001,Pneumatikset,0,SATZ,,\n"
    assert client.post("/inventory/import", files={"file": ("cleared.csv", cleared)}, follow_redirects=False).status_code == 303
    with client.app.state.database.connect() as connection:
        item = connection.execute("SELECT * FROM inventory_items WHERE sku='PN-001'").fetchone()
    assert item["sales_price"] == item["sales_unit"] == ""
    assert (item["supplier_code"], item["purchase_price"], item["currency"]) == ("L-001", "90", "EUR")
