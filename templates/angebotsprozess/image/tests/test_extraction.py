from openpyxl import Workbook

from app.extraction import extract_text


def test_extract_text_file(tmp_path):
    source = tmp_path / "anforderungen.txt"
    source.write_text("Die Maschine muss CE-konform sein.", encoding="utf-8")
    assert "CE-konform" in extract_text(source)


def test_extract_xlsx_with_sheet_and_cells(tmp_path):
    source = tmp_path / "material.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Stückliste"
    sheet.append(["Artikel", "Menge"])
    sheet.append(["Motor", 2])
    workbook.save(source)

    result = extract_text(source)
    assert "[Tabelle: Stückliste]" in result
    assert "Motor | 2" in result
