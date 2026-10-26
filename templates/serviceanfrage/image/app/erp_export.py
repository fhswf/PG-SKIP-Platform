"""CSV handoffs derived only from the saved action snapshot."""
import csv
from decimal import Decimal, InvalidOperation
import io


CSV_HANDOFFS = {"Materialbestellung": "material", "Vertriebsanfrage": "sales"}
CSV_ACTIONS = frozenset({*CSV_HANDOFFS, "Wartungsauftrag"})


def _csv_text(value) -> str:
    """Keep spreadsheet programs from treating customer-supplied text as a formula."""
    text = "" if value is None else str(value)
    probe = text.lstrip()
    if text and (ord(text[0]) < 32 or ord(text[0]) == 127
                 or (probe and (probe[0] in "=+-@" or ord(probe[0]) < 32 or ord(probe[0]) == 127))):
        return "'" + text
    return text


def _csv_unit(value) -> str:
    unit = str(value or "").strip().upper().rstrip(".")
    return {"STÜCK": "STK", "STUECK": "STK", "STUCK": "STK", "SET": "SATZ", "SETS": "SATZ", "SÄTZE": "SATZ"}.get(unit, unit)


def _csv_number(value, *, quantity: bool = False) -> str:
    # Simple CSV exports retain explicit precision, independently of SAP's
    # numeric constraints. Scientific notation avoids unbounded formatting.
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        return ""
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return ""
    if not number.is_finite() or number < 0 or (quantity and number == 0):
        return ""
    if not number:
        return "0"
    if abs(number.as_tuple().exponent) > 1000:
        return str(number)
    formatted = format(number, "f")
    return formatted.rstrip("0").rstrip(".") if "." in formatted else formatted


def _write_csv(headers, rows) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter=";", lineterminator="\r\n")
    writer.writerow(headers)
    writer.writerows(tuple(_csv_text(value) for value in row) for row in rows)
    return output.getvalue().encode("utf-8-sig")


def _order_data(payload, key):
    order = payload.get(key)
    order = order if isinstance(order, dict) else {}
    history = order.get("lines")
    history = [line for line in history if isinstance(line, dict)] if isinstance(history, list) else []
    materials = payload.get("material_items")
    materials = [line for line in materials if isinstance(line, dict)] if isinstance(materials, list) else []
    positions = history or materials or [{"sku": payload.get("spare_part_ref") or ""}]
    inventory = payload.get("inventory_items")
    inventory = inventory if isinstance(inventory, list) else []
    masters = {str(row["sku"]).upper(): row for row in inventory if isinstance(row, dict) and row.get("sku")}
    return order, history, positions, masters


def build_purchase_csv_export(action: dict, payload: dict) -> bytes:
    """Export available procurement facts from the immutable action snapshot."""
    if action.get("action_type") != "Materialbestellung":
        raise ValueError("Für diese Aktion ist kein Einkaufs-CSV-Export vorgesehen.")
    saved_order, history, positions, masters = _order_data(payload, "purchase_order")
    created_at = action.get("created_at")
    document_date = saved_order.get("doc_date") or (created_at[:10] if isinstance(created_at, str) else "")
    reference = saved_order.get("reference") or f"SKIP-SRV-{action.get('service_request_id', '')}-EK"
    headers = ("Bestellreferenz", "Vorgangsnummer", "Lieferantennummer", "Artikelnummer", "SAP-Artikelnummer", "Artikelbezeichnung", "Menge", "Einheit", "Nettopreis", "Währung", "Lagercode", "Belegdatum", "Lieferdatum")
    rows = []
    for line in positions:
        sku = line.get("sku") or line.get("item_code") or ""
        master = masters.get(str(sku).upper(), {})
        requested_unit, price_unit = line.get("unit") or "", master.get("purchase_unit") or ""
        price = line.get("unit_price", line.get("price_unit")) if history else master.get("purchase_price")
        if not history and requested_unit and price_unit and _csv_unit(requested_unit) != _csv_unit(price_unit):
            price = None
        values = (reference, action.get("service_request_id"), saved_order.get("vendor_code") if history else master.get("supplier_code"),
                  sku, line.get("item_code") if history else master.get("sap_item_code"),
                  line.get("description") or master.get("description"), _csv_number(line.get("quantity"), quantity=True),
                  requested_unit or price_unit, _csv_number(price), saved_order.get("currency") if history else master.get("currency"),
                  line.get("warehouse_code") if history else master.get("warehouse_code"), document_date, saved_order.get("due_date"))
        rows.append(values)
    return _write_csv(headers, rows)


def build_sales_csv_export(action: dict, payload: dict) -> bytes:
    """Export available sales facts, without mandatory ERP master data or guesses."""
    if action.get("action_type") != "Vertriebsanfrage":
        raise ValueError("Für diese Aktion ist kein Vertriebs-CSV-Export vorgesehen.")
    saved_order, history, positions, masters = _order_data(payload, "sales_order")
    headers = ("Vorgangsnummer", "Kunde", "E-Mail", "Betreff", "Kategorie", "Priorität", "Artikelnummer", "Artikelbezeichnung", "Menge", "Einheit", "Nettopreis", "Währung")
    common = (action.get("service_request_id"), payload.get("customer"), payload.get("recipient"),
              payload.get("request_subject") or payload.get("subject"), payload.get("category"), payload.get("priority"))
    rows = []
    for line in positions:
        sku = line.get("sku") or line.get("item_code") or ""
        master = masters.get(str(sku).upper(), {})
        requested_unit, price_unit = line.get("unit") or "", master.get("sales_unit") or ""
        unit = requested_unit or price_unit
        currency = saved_order.get("currency") if history else master.get("currency")
        # A saved sales-order price belongs to its own currency and unit. Never
        # replace an absent historical price with a current or purchasing price.
        price = line.get("unit_price") if history else master.get("sales_price")
        if not history and requested_unit and price_unit and _csv_unit(requested_unit) != _csv_unit(price_unit):
            price = None
        values = (*common, sku, line.get("description") or master.get("description"),
                  _csv_number(line.get("quantity"), quantity=True), unit, _csv_number(price), currency)
        rows.append(values)
    return _write_csv(headers, rows)


def build_csv_export(action: dict, payload: dict) -> bytes:
    """Export a saved internal handoff, never the mutable current request."""
    action_type = action["action_type"]
    if action_type == "Materialbestellung":
        return build_purchase_csv_export(action, payload)
    if action_type == "Vertriebsanfrage":
        return build_sales_csv_export(action, payload)
    if action_type not in CSV_ACTIONS:
        raise ValueError("Für diese Aktion ist kein CSV-Export vorgesehen")
    fields = {
        "Typ": action_type,
        "Status": "Entwurf",
        "Erstellt_am": action["created_at"],
        "Kunde": payload.get("customer"),
        "Kunden_E-Mail": payload.get("recipient"),
        "Betreff": payload.get("request_subject") or payload.get("subject"),
        "Kategorie": payload.get("category"),
        "Priorität": payload.get("priority"),
        "Artikelnummer": payload.get("spare_part_ref"),
        "Menge": payload.get("requested_quantity"),
        "Einheit": payload.get("unit"),
        "Bestandsstatus": payload.get("inventory_status"),
        "Bestandsdetails": payload.get("inventory_detail"),
        "Interner_Text": payload.get("internal_note") or payload.get("body"),
        "Originalanfrage": payload.get("request_text"),
    }
    return _write_csv(("Vorgang_ID", "Aktion_ID", *fields), [
        (action["service_request_id"], action.get("id"), *fields.values()),
    ])
