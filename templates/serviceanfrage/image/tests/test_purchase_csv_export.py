import copy
import csv
import io

import pytest

from app.erp_export import build_purchase_csv_export


def purchase_snapshot():
    action = {"id": 51, "service_request_id": 24, "action_type": "Materialbestellung", "created_at": "2026-10-21T08:00:00+00:00"}
    payload = {
        "customer": "Kundenname ist kein Lieferant", "internal_note": "Interne Diagnose nicht exportieren",
        "request_text": "Originalanfrage nicht in der Bestellübersicht",
        "material_items": [{"sku": "PN-001", "quantity": 2, "unit": "SATZ"}, {"sku": "DR-001", "quantity": 3, "unit": "STK"}],
        "inventory_items": [
            {"sku": "PN-001", "sap_item_code": "000PN-001", "description": 'Pneumatikset; "Müller"', "stock": 0,
             "supplier_code": "V00042", "warehouse_code": "01", "purchase_price": "90.50", "purchase_unit": "SATZ",
             "sales_price": "149.50", "sales_unit": "SATZ", "currency": "EUR"},
            {"sku": "DR-001", "sap_item_code": "000DR-001", "description": "Filterdruckregler", "stock": 99,
             "supplier_code": "V00043", "warehouse_code": "02", "purchase_price": "60.00", "purchase_unit": "STK",
             "sales_price": "80.00", "sales_unit": "STK", "currency": "EUR"},
        ],
    }
    return action, payload


def rows(content):
    return list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline=""), delimiter=";"))


def test_purchase_csv_has_one_row_per_material_with_purchase_prices_and_requested_quantities():
    action, payload = purchase_snapshot()
    content = build_purchase_csv_export(action, payload)
    assert content.startswith(b"\xef\xbb\xbf")
    assert b"\n" not in content.replace(b"\r\n", b"")
    data = rows(content)
    assert len(data) == 2
    assert list(data[0]) == ["Bestellreferenz", "Vorgangsnummer", "Lieferantennummer", "Artikelnummer", "SAP-Artikelnummer", "Artikelbezeichnung", "Menge", "Einheit", "Nettopreis", "Währung", "Lagercode", "Belegdatum", "Lieferdatum"]
    assert data[0] == {"Bestellreferenz": "SKIP-SRV-24-EK", "Vorgangsnummer": "24", "Lieferantennummer": "V00042",
        "Artikelnummer": "PN-001", "SAP-Artikelnummer": "000PN-001", "Artikelbezeichnung": 'Pneumatikset; "Müller"',
        "Menge": "2", "Einheit": "SATZ", "Nettopreis": "90.5", "Währung": "EUR", "Lagercode": "01", "Belegdatum": "2026-10-21", "Lieferdatum": ""}
    assert (data[1]["Lieferantennummer"], data[1]["Menge"], data[1]["Nettopreis"]) == ("V00043", "3", "60")
    for private in ("customer", "internal_note", "request_text"):
        assert payload[private] not in content.decode("utf-8-sig")


def test_purchase_csv_preserves_historical_values_over_material_and_master_values():
    action, payload = purchase_snapshot()
    payload["purchase_order"] = {"reference": "HISTORIE-42", "vendor_code": "V-HIST", "currency": "USD",
        "doc_date": "2026-09-01", "due_date": "2026-09-10", "lines": [{"sku": "PN-001", "item_code": "SAP-HIST",
            "description": "Historischer Einkauf", "quantity": "7.50", "unit": "SATZ", "unit_price": "85.25", "warehouse_code": "HIST"}]}
    data = rows(build_purchase_csv_export(action, payload))
    assert len(data) == 1
    assert (data[0]["Bestellreferenz"], data[0]["Lieferantennummer"], data[0]["SAP-Artikelnummer"], data[0]["Menge"], data[0]["Nettopreis"], data[0]["Währung"], data[0]["Lagercode"], data[0]["Belegdatum"], data[0]["Lieferdatum"]) == (
        "HISTORIE-42", "V-HIST", "SAP-HIST", "7.5", "85.25", "USD", "HIST", "2026-09-01", "2026-09-10")
    payload["purchase_order"]["lines"][0]["unit_price"] = None
    assert rows(build_purchase_csv_export(action, payload))[0]["Nettopreis"] == ""


def test_purchase_csv_needs_no_supplier_codes_prices_or_dates_and_never_uses_sales_prices_or_stock_quantities():
    action, _ = purchase_snapshot()
    action.pop("created_at")
    payload = {"material_items": [{"sku": "PN-001", "quantity": None, "unit": ""}],
               "inventory_items": [{"sku": "PN-001", "stock": 99, "sales_price": "149.50", "sales_unit": "SATZ"}]}
    row = rows(build_purchase_csv_export(action, payload))[0]
    assert row["Artikelnummer"] == "PN-001"
    assert all(row[name] == "" for name in ("Menge", "Einheit", "Nettopreis", "Währung", "Lieferantennummer", "SAP-Artikelnummer", "Lagercode", "Belegdatum", "Lieferdatum"))


def test_purchase_reference_fallback_has_no_inferred_quantity_and_no_article_still_has_one_data_row():
    action, _ = purchase_snapshot()
    row = rows(build_purchase_csv_export(action, {"spare_part_ref": "PN-001", "requested_quantity": 9}))[0]
    assert (row["Artikelnummer"], row["Menge"]) == ("PN-001", "")
    data = rows(build_purchase_csv_export(action, {}))
    assert len(data) == 1
    assert (data[0]["Bestellreferenz"], data[0]["Vorgangsnummer"], data[0]["Artikelnummer"], data[0]["Menge"]) == ("SKIP-SRV-24-EK", "24", "", "")


@pytest.mark.parametrize("requested_unit,price_unit,expected_price", [("STK", "SATZ", ""), ("Stück", "STK", "90.5"), ("Sets", "SATZ", "90.5")])
def test_purchase_csv_blanks_incompatible_unit_price_instead_of_converting(requested_unit, price_unit, expected_price):
    action, payload = purchase_snapshot()
    payload["material_items"] = [{"sku": "PN-001", "quantity": 2, "unit": requested_unit}]
    payload["inventory_items"][0]["purchase_unit"] = price_unit
    row = rows(build_purchase_csv_export(action, payload))[0]
    assert (row["Menge"], row["Einheit"], row["Nettopreis"]) == ("2", requested_unit, expected_price)


@pytest.mark.parametrize("value", (None, "", "NaN", "Infinity", "-1", "=1+1"))
def test_purchase_csv_invalid_optional_numbers_are_empty_without_blocking_export(value):
    action, payload = purchase_snapshot()
    payload["material_items"] = [{"sku": "PN-001", "quantity": value, "unit": "SATZ"}]
    payload["inventory_items"][0]["purchase_price"] = value
    row = rows(build_purchase_csv_export(action, payload))[0]
    assert row["Menge"] == row["Nettopreis"] == ""


def test_purchase_csv_preserves_explicit_precision_and_zero_price_without_rounding():
    action, payload = purchase_snapshot()
    payload["material_items"] = [{"sku": "PN-001", "quantity": "0.123456789", "unit": "SATZ"}]
    payload["inventory_items"][0]["purchase_price"] = "0.000000123456789"
    row = rows(build_purchase_csv_export(action, payload))[0]
    assert (row["Menge"], row["Nettopreis"]) == ("0.123456789", "0.000000123456789")
    payload["inventory_items"][0]["purchase_price"] = "0.00"
    assert rows(build_purchase_csv_export(action, payload))[0]["Nettopreis"] == "0"


def test_purchase_csv_protects_text_formula_cells_without_using_them_as_numeric_values():
    action, payload = purchase_snapshot()
    payload["material_items"] = [{"sku": "=Artikel", "quantity": "=1+1", "unit": "+STK"}]
    payload["inventory_items"] = [{"sku": "=Artikel", "sap_item_code": "-SAP", "supplier_code": "+Lieferant", "description": "@Beschreibung",
        "purchase_price": "0", "purchase_unit": "+STK", "warehouse_code": "=Lager", "currency": "=EUR"}]
    row = rows(build_purchase_csv_export(action, payload))[0]
    for name in ("Artikelnummer", "SAP-Artikelnummer", "Lieferantennummer", "Artikelbezeichnung", "Einheit", "Lagercode", "Währung"):
        assert row[name].startswith("'")
    assert row["Menge"] == ""
    assert row["Nettopreis"] == "0"


def test_purchase_csv_uses_only_immutable_snapshot_and_does_not_mutate_payload():
    action, payload = purchase_snapshot()
    original = copy.deepcopy(payload)
    content = build_purchase_csv_export(action, payload)
    assert payload == original
    assert build_purchase_csv_export(copy.deepcopy(action), copy.deepcopy(payload)) == content


@pytest.mark.parametrize("action_type", ("Vertriebsanfrage", "Wartungsauftrag", "Support-Ticket"))
def test_purchase_csv_rejects_other_workflow_actions(action_type):
    action, payload = purchase_snapshot()
    action["action_type"] = action_type
    with pytest.raises(ValueError, match="kein Einkaufs-CSV-Export"):
        build_purchase_csv_export(action, payload)
