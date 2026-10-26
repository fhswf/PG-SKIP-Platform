# CSV-Export

Schritt 3 liefert eine CSV mit UTF-8-BOM, Semikolon und Dezimalpunkt; eine Zeile je Materialposition.

- **Materialbestellung:** Lieferant, Artikel, Menge, Einkaufspreis und Bestelldaten.
- **Vertriebsanfrage:** Kunde, Artikel, Menge und Verkaufspreis.

Fehlende Angaben bleiben leer. Bestände ersetzen keine Bestellmengen; Einkaufs- und Verkaufspreise bleiben getrennt. Bei abweichenden Einheiten bleibt der Preis leer. Gespeicherte Exporte behalten ihre ursprünglichen Daten.

Die Dateien benötigen eine zum ERP passende Feldzuordnung. Der Download legt keine Bestellung oder keinen Auftrag an. Genaue Spalten: [erp_export.py](../image/app/erp_export.py).
