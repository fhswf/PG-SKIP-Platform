# Testdateien für den Angebotsprozess

Alle Dateien beschreiben das fiktive Projekt **Verpackungslinie VP-2026** und
können gemeinsam in einen Angebotsvorgang hochgeladen werden.

| Datei | Testzweck |
| --- | --- |
| `01_lastenheft_verpackungslinie.pdf` | PDF-Textextraktion, Leistung, Sicherheit und Termine |
| `02_technische_anforderungen.docx` | DOCX-Absätze und technischer Klärungspunkt |
| `03_materialbedarf.xlsx` | Tabellenextraktion und Materialvorschlag |
| `04_kundenmail.eml` | E-Mail-Extraktion und kaufmännische Anforderungen |
| `05_besprechungsnotiz_scan.png` | OCR-Verarbeitung eines Bildes |
| `06_lieferbedingungen.txt` | Einfache Textverarbeitung |
| `07_angebotsvorlage_skip.docx` | Gestaltete Angebotsvorlage mit allen unterstützten Platzhaltern |

Empfohlene Stammdaten:

- Kunde: `Muster Maschinenbau GmbH`
- Projekt: `Verpackungslinie VP-2026`
- Angebotsnummer: `ANG-2026-0042`
- Angebotsfrist: `15.09.2026`
- Sprache: Deutsch
- Währung: EUR

Die Dateien lassen sich reproduzierbar neu erzeugen:

```powershell
python templates/angebotsprozess/testdata/generate_samples.py
```
