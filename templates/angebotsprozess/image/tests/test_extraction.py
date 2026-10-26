from openpyxl import Workbook

from app.documents.extraction import extract_text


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


def test_semicolon_csv_keeps_decimal_commas(tmp_path):
    path = tmp_path / 'variants.csv'
    path.write_text('Variante;Gewicht_kg;Jahresmenge_Stk\nNG42-A;2,4;48000\n', encoding='utf-8')
    assert extract_text(path) == 'Variante | Gewicht_kg | Jahresmenge_Stk\nNG42-A | 2,4 | 48000'
    path.write_text('', encoding='utf-8')
    assert extract_text(path) == ''
