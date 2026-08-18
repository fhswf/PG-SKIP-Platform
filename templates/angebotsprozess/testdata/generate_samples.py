"""Generate deterministic sample uploads for the Angebotsprozess MVP."""

from email.message import EmailMessage
from pathlib import Path

import fitz
from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from PIL import Image, ImageDraw, ImageFont


OUTPUT = Path(__file__).parent
NAVY = "173A4C"
TEAL = "16867A"
LIGHT = "E8EFF1"


def _shade_cell(cell, color: str) -> None:
    properties = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:fill"), color)
    properties.append(shading)


def _set_cell_margins(cell, top: int = 120, start: int = 140, bottom: int = 120, end: int = 140) -> None:
    properties = cell._tc.get_or_add_tcPr()
    margins = properties.first_child_found_in("w:tcMar")
    if margins is None:
        margins = OxmlElement("w:tcMar")
        properties.append(margins)
    for edge, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = OxmlElement(f"w:{edge}")
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")
        margins.append(node)


def create_offer_template() -> None:
    document = Document()
    section = document.sections[0]
    section.top_margin = Cm(1.8)
    section.bottom_margin = Cm(1.7)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)

    styles = document.styles
    styles["Normal"].font.name = "Aptos"
    styles["Normal"].font.size = Pt(10.5)
    styles["Title"].font.name = "Aptos Display"
    styles["Title"].font.size = Pt(28)
    styles["Title"].font.bold = True
    styles["Title"].font.color.rgb = RGBColor.from_string(NAVY)
    styles["Heading 1"].font.name = "Aptos Display"
    styles["Heading 1"].font.color.rgb = RGBColor.from_string(NAVY)

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    header_run = header.add_run("SKIP  |  ANGEBOTSPROZESS")
    header_run.bold = True
    header_run.font.size = Pt(9)
    header_run.font.color.rgb = RGBColor.from_string(TEAL)

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer_run = footer.add_run("Vertraulich · Erstellt mit der SKIP Plattform")
    footer_run.font.size = Pt(8)
    footer_run.font.color.rgb = RGBColor(100, 116, 124)

    eyebrow = document.add_paragraph()
    eyebrow.paragraph_format.space_after = Pt(6)
    run = eyebrow.add_run("ANGEBOT")
    run.bold = True
    run.font.size = Pt(11)
    run.font.color.rgb = RGBColor.from_string(TEAL)

    title = document.add_paragraph("{{PROJEKT}}", style="Title")
    title.paragraph_format.space_after = Pt(7)
    customer = document.add_paragraph()
    customer.paragraph_format.space_after = Pt(24)
    customer_run = customer.add_run("für {{KUNDE}}")
    customer_run.font.size = Pt(16)
    customer_run.font.color.rgb = RGBColor(76, 94, 103)

    table = document.add_table(rows=3, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    metadata = (
        ("Angebotsnummer", "{{ANGEBOTSNUMMER}}"),
        ("Gewünschter Liefertermin", "{{LIEFERTERMIN}}"),
        ("Angebotswährung", "{{WAEHRUNG}}"),
    )
    for row, (label, value) in zip(table.rows, metadata):
        label_cell, value_cell = row.cells
        label_cell.width = Cm(5.4)
        value_cell.width = Cm(10.2)
        label_cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        value_cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        _shade_cell(label_cell, NAVY)
        _shade_cell(value_cell, LIGHT)
        _set_cell_margins(label_cell)
        _set_cell_margins(value_cell)
        label_run = label_cell.paragraphs[0].add_run(label)
        label_run.bold = True
        label_run.font.color.rgb = RGBColor(255, 255, 255)
        value_run = value_cell.paragraphs[0].add_run(value)
        value_run.bold = True
        value_run.font.color.rgb = RGBColor.from_string(NAVY)

    document.add_paragraph()
    salutation = document.add_paragraph("Sehr geehrte Damen und Herren,")
    salutation.paragraph_format.space_after = Pt(8)
    introduction = document.add_paragraph(
        "vielen Dank für Ihre Anfrage. Nachfolgend erhalten Sie unser Angebot für das Projekt "
        "{{PROJEKT}}. Die Leistungsbeschreibung basiert auf den gemeinsam geprüften und "
        "freigegebenen Kundenanforderungen."
    )
    introduction.paragraph_format.space_after = Pt(12)

    note = document.add_table(rows=1, cols=1).cell(0, 0)
    _shade_cell(note, "E2EFED")
    _set_cell_margins(note, top=160, start=180, bottom=160, end=180)
    note_run = note.paragraphs[0].add_run(
        "Hinweis: Angebotsinhalt, Lieferumfang, kundenseitige Leistungen und Optionen werden "
        "durch die SKIP Plattform ab der folgenden Seite ergänzt."
    )
    note_run.font.color.rgb = RGBColor.from_string(NAVY)

    document.add_page_break()
    document.save(OUTPUT / "07_angebotsvorlage_skip.docx")


def create_pdf() -> None:
    document = fitz.open()
    page = document.new_page(width=595, height=842)
    text = """Lastenheft - Automatische Verpackungslinie

Kunde: Muster Maschinenbau GmbH
Projekt: Verpackungslinie VP-2026

1. Leistung
Die Anlage muss mindestens 200 Kartons pro Stunde verarbeiten.
Die Verfuegbarkeit soll im Dreischichtbetrieb mindestens 95 Prozent betragen.

2. Sicherheit
Die Anlage muss die Maschinenrichtlinie und die geltenden CE-Anforderungen erfuellen.
Ein Not-Halt-Konzept und eine verriegelte Schutzumhausung sind erforderlich.

3. Termine
Die Lieferung muss spaetestens am 30. November 2026 erfolgen.
Die Inbetriebnahme soll innerhalb von zehn Arbeitstagen abgeschlossen sein.

4. Dokumentation
Die technische Dokumentation muss in deutscher Sprache geliefert werden.
Schaltplaene, Wartungsplan und Ersatzteilliste sind erforderlich.
"""
    page.insert_textbox(fitz.Rect(55, 55, 540, 790), text, fontsize=11, lineheight=1.35)
    document.save(OUTPUT / "01_lastenheft_verpackungslinie.pdf")
    document.close()


def create_docx() -> None:
    document = Document()
    document.add_heading("Technische Kundenanforderungen", 0)
    document.add_paragraph("Projekt VP-2026 – Ergänzung zum Lastenheft")
    requirements = [
        "Die Steuerung muss mit einer Siemens S7-1500 ausgeführt werden.",
        "Die Bedienoberfläche soll deutsch und englisch unterstützen.",
        "Für Formatwechsel ist eine maximale Umrüstzeit von 15 Minuten erforderlich.",
        "Die Anlage muss Produktions- und Störungsdaten über OPC UA bereitstellen.",
        "Der Schaltschrank soll für eine Umgebungstemperatur bis 40 °C ausgelegt sein.",
    ]
    for requirement in requirements:
        document.add_paragraph(requirement, style="List Bullet")
    document.add_heading("Offener Punkt", level=1)
    document.add_paragraph("Die endgültige Position der Bedienkonsole muss beim Layout-Review geklärt werden.")
    document.save(OUTPUT / "02_technische_anforderungen.docx")


def create_xlsx() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Materialbedarf"
    sheet.append(["Position", "Artikel", "Beschreibung", "Menge", "Einheit", "Vorgabe"])
    rows = [
        (10, "S7-1515", "SPS Siemens S7-1500", 1, "Stk.", "muss eingesetzt werden"),
        (20, "HMI-15", "15-Zoll Bedienpanel", 1, "Stk.", "deutsch und englisch"),
        (30, "MOTOR-075", "Getriebemotor 0,75 kW", 4, "Stk.", "IE4-Effizienz erforderlich"),
        (40, "SENSOR-LS", "Lichtschranke", 8, "Stk.", "IP67 erforderlich"),
        (50, "GUARD", "Schutzzaun mit Sicherheitstüren", 12, "m", "verriegelte Ausführung"),
    ]
    for row in rows:
        sheet.append(row)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="31546D")
    for column, width in {"A": 10, "B": 18, "C": 38, "D": 10, "E": 10, "F": 32}.items():
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A2"
    workbook.save(OUTPUT / "03_materialbedarf.xlsx")


def create_email() -> None:
    message = EmailMessage()
    message["From"] = "einkauf@muster-maschinenbau.example"
    message["To"] = "vertrieb@skip.example"
    message["Subject"] = "Ergänzungen zur Anfrage VP-2026"
    message.set_content(
        """Guten Tag,

bitte berücksichtigen Sie für das Angebot folgende Ergänzungen:

- Das Gesamtbudget soll 450.000 EUR nicht überschreiten.
- Das Angebot muss bis zum 15. September 2026 vorliegen.
- Die Gewährleistung soll mindestens 24 Monate betragen.
- Schulungen für sechs Mitarbeitende sind erforderlich.

Die Verpackungsmaterialien werden kundenseitig bereitgestellt.

Freundliche Grüße
Max Mustermann
"""
    )
    (OUTPUT / "04_kundenmail.eml").write_bytes(message.as_bytes())


def create_scan() -> None:
    image = Image.new("RGB", (1400, 850), "white")
    draw = ImageDraw.Draw(image)
    try:
        title_font = ImageFont.truetype("arial.ttf", 40)
        text_font = ImageFont.truetype("arial.ttf", 30)
    except OSError:
        title_font = ImageFont.load_default(size=40)
        text_font = ImageFont.load_default(size=30)
    draw.text((80, 70), "HANDNOTIZ ZUM KUNDENTERMIN", fill="black", font=title_font)
    lines = [
        "Projekt: Verpackungslinie VP-2026",
        "Die Abnahme muss im Werk des Lieferanten stattfinden.",
        "Ein Probebetrieb mit 2.000 Kartons ist erforderlich.",
        "Der Geraeuschpegel soll unter 75 dB(A) liegen.",
        "Fernwartungszugang muss mit der IT abgestimmt werden.",
    ]
    for index, line in enumerate(lines):
        draw.text((80, 175 + index * 100), line, fill="black", font=text_font)
    image.save(OUTPUT / "05_besprechungsnotiz_scan.png")


def create_text() -> None:
    (OUTPUT / "06_lieferbedingungen.txt").write_text(
        """Lieferbedingungen VP-2026

Die Lieferung muss frei Werk Musterstadt erfolgen.
Die Verpackung soll für Straßentransport geeignet sein.
Für die Montage sind zwei Servicetechniker erforderlich.
Die Endabnahme muss durch den Projektleiter des Kunden freigegeben werden.
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    create_pdf()
    create_docx()
    create_xlsx()
    create_email()
    create_scan()
    create_text()
    create_offer_template()
    print(f"Testdateien erstellt in {OUTPUT.resolve()}")
