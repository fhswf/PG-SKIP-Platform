import copy
import csv
import io

import pytest

from app.erp_export import build_sales_csv_export


def sales_snapshot():
    action = {"id": 51, "service_request_id": 24, "action_type": "Vertriebsanfrage"}
    payload = {
        "customer": 'Müller; "Anlagenbau"', "recipient": "kunde@example.org", "request_subject": "Zwei Ersatzteile",
        "category": "Anfrage", "priority": "normal", "request_text": "Die Originalanfrage gehört nicht in die CSV.",
        "internal_note": "Die interne Diagnose bleibt intern.",
        "material_items": [{"sku": "PN-001", "quantity": 2, "unit": "SATZ", "evidence": "2 Sätze PN-001"},
                           {"sku": "DR-001", "quantity": 3, "unit": "STK", "evidence": "3 Stück DR-001"}],
        "inventory_items": [{"sku": "PN-001", "description": 'Pneumatikset; "Müller"', "stock": 0, "unit": "SATZ",
                             "sales_price": "149.50", "sales_unit": "SATZ", "purchase_price": "90.00", "currency": "EUR"},
                            {"sku": "DR-001", "description": "Filterdruckregler", "stock": 99, "unit": "STK",
                             "sales_price": "80.00", "sales_unit": "STK", "purchase_price": "60.00", "currency": "EUR"}],
    }
    return action, payload


def rows(content):
    return list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"), newline=""), delimiter=";"))


def test_sales_csv_has_one_business_row_per_material_and_only_sales_prices_and_requested_quantities():
    action, payload = sales_snapshot()
    content = build_sales_csv_export(action, payload)
    assert content.startswith(b"\xef\xbb\xbf")
    assert b"\n" not in content.replace(b"\r\n", b"")
    data = rows(content)
    assert len(data) == 2
    assert list(data[0]) == ["Vorgangsnummer", "Kunde", "E-Mail", "Betreff", "Kategorie", "Priorität", "Artikelnummer", "Artikelbezeichnung", "Menge", "Einheit", "Nettopreis", "Währung"]
    assert data[0] == {"Vorgangsnummer": "24", "Kunde": 'Müller; "Anlagenbau"', "E-Mail": "kunde@example.org",
        "Betreff": "Zwei Ersatzteile", "Kategorie": "Anfrage", "Priorität": "normal", "Artikelnummer": "PN-001",
        "Artikelbezeichnung": 'Pneumatikset; "Müller"', "Menge": "2", "Einheit": "SATZ", "Nettopreis": "149.5", "Währung": "EUR"}
    assert (data[1]["Artikelnummer"], data[1]["Menge"], data[1]["Nettopreis"]) == ("DR-001", "3", "80")
    for private_field in ("request_text", "internal_note"):
        assert payload[private_field] not in content.decode("utf-8-sig")
    assert "evidence" not in content.decode("utf-8-sig")


def test_sales_csv_needs_no_erp_codes_dates_or_prices_and_keeps_absent_values_empty():
    action, _ = sales_snapshot()
    payload = {"customer": "Ansprechpartner", "material_items": [{"sku": "PN-001", "quantity": None, "unit": ""}],
               "inventory_items": [{"sku": "PN-001", "stock": 9, "purchase_price": "90", "purchase_unit": "SATZ"}]}
    data = rows(build_sales_csv_export(action, payload))[0]
    assert data["Artikelnummer"] == "PN-001"
    assert data["Menge"] == data["Nettopreis"] == data["Einheit"] == data["Währung"] == ""


def test_sales_csv_uses_historical_sale_data_over_new_material_and_master_values():
    action, payload = sales_snapshot()
    payload["sales_order"] = {"currency": "USD", "customer_code": "C123", "lines": [
        {"sku": "PN-001", "item_code": "SAP-PN001", "description": "Geprüfter historischer Artikel", "quantity": "7.50",
         "unit": "SATZ", "unit_price": "125.25", "warehouse_code": "01"}]}
    data = rows(build_sales_csv_export(action, payload))
    assert len(data) == 1
    assert (data[0]["Artikelbezeichnung"], data[0]["Menge"], data[0]["Nettopreis"], data[0]["Währung"]) == (
        "Geprüfter historischer Artikel", "7.5", "125.25", "USD")
    payload["sales_order"]["lines"][0]["unit_price"] = None
    assert rows(build_sales_csv_export(action, payload))[0]["Nettopreis"] == ""


def test_sales_csv_falls_back_to_known_reference_without_guessing_a_quantity():
    action, _ = sales_snapshot()
    payload = {"spare_part_ref": "PN-001", "requested_quantity": 12, "request_text": "Bitte zwölf Sets prüfen.",
               "inventory_items": [{"sku": "PN-001", "stock": 99, "description": "Pneumatikset", "sales_price": "149.5", "sales_unit": "SATZ", "currency": "EUR"}]}
    data = rows(build_sales_csv_export(action, payload))
    assert len(data) == 1
    assert data[0]["Artikelnummer"] == "PN-001"
    assert data[0]["Menge"] == ""
    assert data[0]["Artikelbezeichnung"] == "Pneumatikset"


def test_sales_csv_without_articles_still_contains_one_row_with_known_business_details():
    action, _ = sales_snapshot()
    data = rows(build_sales_csv_export(action, {"customer": "Firma Beispiel", "subject": "Beratung", "category": "Anfrage"}))
    assert len(data) == 1
    assert (data[0]["Kunde"], data[0]["Betreff"]) == ("Firma Beispiel", "Beratung")
    assert all(data[0][name] == "" for name in ("Artikelnummer", "Artikelbezeichnung", "Menge", "Einheit", "Nettopreis", "Währung"))


@pytest.mark.parametrize("requested_unit,price_unit,expected_price", [("STK", "SATZ", ""), ("Stück", "STK", "149.5"), ("Sets", "SATZ", "149.5")])
def test_sales_csv_does_not_apply_price_for_another_unit_or_invent_a_conversion(requested_unit, price_unit, expected_price):
    action, payload = sales_snapshot()
    payload["material_items"] = [{"sku": "PN-001", "quantity": 2, "unit": requested_unit}]
    payload["inventory_items"][0]["sales_unit"] = price_unit
    data = rows(build_sales_csv_export(action, payload))[0]
    assert (data["Menge"], data["Einheit"], data["Nettopreis"]) == ("2", requested_unit, expected_price)


@pytest.mark.parametrize("value", (None, "", "NaN", "Infinity", "-1", "=1+1"))
def test_sales_csv_invalid_optional_numbers_remain_empty_instead_of_blocking_export(value):
    action, payload = sales_snapshot()
    payload["material_items"] = [{"sku": "PN-001", "quantity": value, "unit": "SATZ"}]
    payload["inventory_items"][0]["sales_price"] = value
    data = rows(build_sales_csv_export(action, payload))[0]
    assert data["Menge"] == data["Nettopreis"] == ""


def test_sales_csv_preserves_explicit_zero_price_and_protects_excel_text_cells():
    action, payload = sales_snapshot()
    payload.update(customer="=HYPERLINK(1)", recipient="+adresse", request_subject="@Betreff", category="-Kategorie", priority=" \t=1")
    payload["material_items"] = [{"sku": "=Artikel", "quantity": 2, "unit": "+STK"}]
    payload["inventory_items"] = [{"sku": "=Artikel", "description": "@Beschreibung", "sales_price": "0.00", "sales_unit": "+STK", "currency": "=EUR"}]
    data = rows(build_sales_csv_export(action, payload))[0]
    assert data["Nettopreis"] == "0"
    assert data["Vorgangsnummer"] == "24"
    for name in ("Kunde", "E-Mail", "Betreff", "Kategorie", "Priorität", "Artikelnummer", "Artikelbezeichnung", "Einheit", "Währung"):
        assert data[name].startswith("'")


def test_sales_csv_reads_only_the_provided_snapshot_and_does_not_mutate_it():
    action, payload = sales_snapshot()
    original = copy.deepcopy(payload)
    content = build_sales_csv_export(action, payload)
    assert payload == original
    assert build_sales_csv_export(copy.deepcopy(action), copy.deepcopy(payload)) == content


@pytest.mark.parametrize("action_type", ("Materialbestellung", "Support-Ticket", "Wartungsauftrag"))
def test_sales_csv_rejects_other_workflow_actions(action_type):
    action, payload = sales_snapshot()
    action["action_type"] = action_type
    with pytest.raises(ValueError, match="kein Vertriebs-CSV-Export"):
        build_sales_csv_export(action, payload)
