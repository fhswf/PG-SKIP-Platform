from app.intelligence import classify, detect_spare_part_ref, lookup_inventory, parse_inventory, retrieve_context


def test_classification_and_priority_cover_all_use_case_categories():
    assert classify("Ersatzteil Artikelnummer P-100 benötigt") == ("Ersatzteil", "normal")
    assert classify("Dringender Produktionsstillstand durch Fehler E42") == ("Störung", "hoch")
    assert classify("Wir möchten einen Termin für die Wartung vereinbaren") == ("Wartung", "normal")
    assert classify("Unverbindliche Frage zu Ihrer Dokumentation") == ("Anfrage", "niedrig")


def test_inventory_reference_and_availability_are_deterministic():
    inventory = [{"sku": "P-100", "description": "Dichtung", "stock": 0, "unit": "Stk."}]
    reference = detect_spare_part_ref("Bitte Ersatzteil Artikelnummer P-100 liefern", inventory)
    assert reference == "P-100"
    status, detail = lookup_inventory(reference, inventory)
    assert status == "nicht verfügbar"
    assert "Bestand 0" in detail


def test_inventory_import_and_rag_retrieval():
    items = parse_inventory(
        "Artikelnummer | Bezeichnung | Bestand | Einheit\nP-100 | Dichtungssatz | 4 | Stk.",
        "bestand.xlsx",
    )
    assert items == [{"sku": "P-100", "description": "Dichtungssatz", "stock": 4.0, "unit": "Stk.", "source_name": "bestand.xlsx"}]
    matches = retrieve_context("Fehler E42 an der Hydraulik", [{"id": 1, "original_name": "hilfe.txt", "extracted_text": "Beim Fehler E42 ist zuerst der Hydraulikdruck zu prüfen."}])
    assert matches and matches[0]["name"] == "hilfe.txt"
    assert "Hydraulikdruck" in matches[0]["excerpt"]
