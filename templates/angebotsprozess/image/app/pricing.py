from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata


DESCRIPTION_HEADERS = {"artikel", "bezeichnung", "beschreibung", "material", "produkt", "leistung", "description"}
SKU_HEADERS = {"artikelnummer", "artikel-nr", "artikelnr", "materialnummer", "sku", "nummer", "nr"}
PRICE_HEADERS = {"preis", "einzelpreis", "nettopreis", "verkaufspreis", "unit price", "unitprice"}
CURRENCY_HEADERS = {"wahrung", "currency", "waehrung"}
UNIT_HEADERS = {"einheit", "unit", "mengeneinheit"}
STOP_WORDS = {
    "aber", "alle", "eine", "einer", "eines", "einem", "einen", "oder", "sowie", "muss", "sind",
    "wird", "werden", "erforderlich", "angeboten", "ausgefuhrt", "material", "leistung", "anlage",
    "the", "and", "with", "from", "shall", "must", "piece", "stuck",
}


def _normal(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _header_kind(value: str) -> str | None:
    normalized = _normal(value)
    for kind, aliases in (
        ("description", DESCRIPTION_HEADERS), ("sku", SKU_HEADERS), ("price", PRICE_HEADERS),
        ("currency", CURRENCY_HEADERS), ("unit", UNIT_HEADERS),
    ):
        if normalized in {_normal(alias) for alias in aliases}:
            return kind
    return None


def parse_decimal(value: object) -> float | None:
    text = str(value or "").strip()
    match = re.search(r"-?\d[\d\s.,']*", text)
    if not match:
        return None
    number = re.sub(r"[\s']", "", match.group(0))
    if "," in number and "." in number:
        if number.rfind(",") > number.rfind("."):
            number = number.replace(".", "").replace(",", ".")
        else:
            number = number.replace(",", "")
    elif "," in number:
        tail = number.rsplit(",", 1)[1]
        number = number.replace(",", ".") if len(tail) <= 2 else number.replace(",", "")
    elif number.count(".") > 1:
        number = number.replace(".", "")
    try:
        return float(number)
    except ValueError:
        return None


def parse_price_entries(text: str, source_name: str, default_currency: str = "EUR") -> list[dict]:
    """Parse table-like extracted text. Rows must have a recognizable description and price column."""
    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("[Tabelle:")]
    entries: list[dict] = []
    header: dict[str, int] | None = None
    for line_number, line in enumerate(lines, 1):
        cells = [cell.strip() for cell in line.split("|")]
        kinds = {kind: index for index, cell in enumerate(cells) if (kind := _header_kind(cell))}
        if "description" in kinds and "price" in kinds:
            header = kinds
            continue
        if not header:
            continue
        if max(header.values()) >= len(cells):
            continue
        description = cells[header["description"]].strip()
        price = parse_decimal(cells[header["price"]])
        if not description or price is None or price < 0:
            continue
        currency = cells[header["currency"]].strip().upper() if "currency" in header and header["currency"] < len(cells) else default_currency
        currency_match = re.search(r"EUR|USD|CHF", currency, re.I)
        entries.append({
            "sku": cells[header["sku"]].strip() if "sku" in header and header["sku"] < len(cells) else "",
            "description": description,
            "unit_price": price,
            "currency": currency_match.group(0).upper() if currency_match else default_currency,
            "unit": cells[header["unit"]].strip() if "unit" in header and header["unit"] < len(cells) else "Stk.",
            "source_locator": f"{source_name}, Zeile {line_number}",
        })
    return entries


def _tokens(value: str) -> set[str]:
    return {token for token in _normal(value).split() if len(token) >= 4 and token not in STOP_WORDS}


def match_price(description: str, entries: list[dict], currency: str) -> dict | None:
    normalized_description = _normal(description)
    description_tokens = _tokens(description)
    best: tuple[float, dict] | None = None
    for entry in entries:
        if entry["currency"] != currency:
            continue
        sku = _normal(entry.get("sku", ""))
        entry_tokens = _tokens(entry["description"])
        if sku and sku in normalized_description:
            score = 10.0
        elif not description_tokens or not entry_tokens:
            continue
        else:
            overlap = description_tokens & entry_tokens
            if not overlap:
                continue
            score = len(overlap) / len(entry_tokens)
            if score < 0.5:
                continue
        if best is None or score > best[0]:
            best = (score, entry)
    return best[1] if best else None
