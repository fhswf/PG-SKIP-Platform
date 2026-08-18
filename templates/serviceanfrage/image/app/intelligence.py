from __future__ import annotations

from dataclasses import dataclass
import json
import re
import unicodedata
from urllib import error, request


CATEGORIES = ("Ersatzteil", "Störung", "Wartung", "Anfrage")
PRIORITIES = ("hoch", "normal", "niedrig")

CATEGORY_KEYWORDS = {
    "Ersatzteil": ("ersatzteil", "artikelnummer", "teilenummer", "materialnummer", "komponente", "austausch", "lagerbestand"),
    "Störung": ("störung", "stoerung", "fehler", "ausfall", "stillstand", "defekt", "alarm", "funktioniert nicht", "reparatur"),
    "Wartung": ("wartung", "inspektion", "serviceeinsatz", "service einsatz", "prüftermin", "prueftermin", "instandhaltung"),
}
HIGH_WORDS = ("produktionsstillstand", "stillstand", "notfall", "dringend", "sofort", "sicherheits", "gefahr", "komplettausfall", "ausgefallen")
LOW_WORDS = ("allgemeine information", "unverbindlich", "bei gelegenheit", "dokumentation", "handbuch", "frage zu")
STOP_WORDS = {"aber", "alle", "eine", "einer", "eines", "einem", "einen", "oder", "sowie", "muss", "sind", "wird", "werden", "bitte", "kunde", "anfrage", "unser", "unsere", "the", "and", "with", "from"}


@dataclass
class AnalysisResult:
    category: str
    priority: str
    spare_part_ref: str
    response_text: str
    mode: str
    warning: str
    direct_solution: bool


def normalize(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def tokens(value: str) -> set[str]:
    return {token for token in normalize(value).split() if len(token) >= 3 and token not in STOP_WORDS}


def classify(text: str) -> tuple[str, str]:
    normalized = normalize(text)
    scores = {category: sum(1 for word in words if normalize(word) in normalized) for category, words in CATEGORY_KEYWORDS.items()}
    category = max(scores, key=scores.get) if max(scores.values(), default=0) else "Anfrage"
    if any(normalize(word) in normalized for word in HIGH_WORDS):
        priority = "hoch"
    elif any(normalize(word) in normalized for word in LOW_WORDS):
        priority = "niedrig"
    else:
        priority = "normal"
    return category, priority


def detect_spare_part_ref(text: str, inventory: list[dict]) -> str:
    pattern = r"(?:artikel(?:nummer|\s*-?\s*nr\.?)|ersatzteil(?:nummer|\s*-?\s*nr\.?)|teilenummer|materialnummer|sku)\s*[:#]?\s*([A-Z0-9][A-Z0-9._/-]{2,})"
    match = re.search(pattern, text, re.I)
    if match:
        return match.group(1).upper()
    normalized_text = normalize(text)
    for item in inventory:
        sku = normalize(item["sku"])
        if sku and re.search(rf"\b{re.escape(sku)}\b", normalized_text):
            return item["sku"]
    return ""


def retrieve_context(query: str, documents: list[dict], limit: int = 3) -> list[dict]:
    query_tokens = tokens(query)
    matches: list[dict] = []
    for document in documents:
        paragraphs = [part.strip() for part in re.split(r"\n\s*\n|(?<=\.)\s+(?=[A-ZÄÖÜ])", document["extracted_text"]) if part.strip()]
        if not paragraphs and document["extracted_text"].strip():
            paragraphs = [document["extracted_text"].strip()]
        for paragraph in paragraphs:
            excerpt = paragraph[:900]
            excerpt_tokens = tokens(excerpt)
            overlap = query_tokens & excerpt_tokens
            if not overlap:
                continue
            score = len(overlap) / max(1, len(query_tokens)) + len(overlap) / max(1, len(excerpt_tokens))
            matches.append({"document_id": document["id"], "name": document["original_name"], "score": score, "excerpt": excerpt})
    matches.sort(key=lambda item: item["score"], reverse=True)
    selected: list[dict] = []
    seen_documents: set[int] = set()
    for match in matches:
        if match["document_id"] in seen_documents:
            continue
        selected.append(match)
        seen_documents.add(match["document_id"])
        if len(selected) == limit:
            break
    return selected


def lookup_inventory(reference: str, inventory: list[dict]) -> tuple[str, str]:
    if not reference:
        return "nicht erforderlich", "Keine Ersatzteilreferenz erkannt"
    normalized_reference = normalize(reference)
    item = next((row for row in inventory if normalize(row["sku"]) == normalized_reference), None)
    if not item:
        return "unbekannt", f"Artikel {reference} ist nicht in der Bestandsliste enthalten"
    stock = float(item["stock"])
    if stock > 0:
        return "verfügbar", f"{item['sku']} · {item['description']} · Bestand {stock:g} {item['unit']}"
    return "nicht verfügbar", f"{item['sku']} · {item['description']} · Bestand 0 {item['unit']}"


def standard_response(customer_name: str, category: str, priority: str, request_text: str, spare_part_ref: str, inventory_status: str, inventory_detail: str, context: list[dict]) -> str:
    greeting = f"Guten Tag {customer_name}," if customer_name else "Guten Tag,"
    lines = [greeting, "", "vielen Dank für Ihre Serviceanfrage. Wir haben Ihr Anliegen aufgenommen und geprüft.", ""]
    if category == "Ersatzteil":
        reference = spare_part_ref or "die angefragte Komponente"
        if inventory_status == "verfügbar":
            lines.append(f"Das Ersatzteil {reference} ist gemäß aktuellem Systembestand verfügbar. {inventory_detail}. Bitte bestätigen Sie die benötigte Menge und die gewünschte Lieferadresse.")
        elif inventory_status == "nicht verfügbar":
            lines.append(f"Das Ersatzteil {reference} ist derzeit nicht auf Lager. Wir prüfen die Ersatzteilbeschaffung und melden uns mit einem voraussichtlichen Liefertermin. Es wurde noch keine Bestellung ausgelöst.")
        else:
            lines.append(f"Für {reference} liegt derzeit keine eindeutige Bestandsinformation vor. Wir prüfen Identität und Verfügbarkeit und melden uns anschließend mit den Lieferinformationen.")
    elif category == "Störung":
        lines.append("Zur schnellen Eingrenzung der Störung prüfen wir die vorliegenden Angaben. Bitte halten Sie Maschinennummer, genaue Fehlermeldung, Zeitpunkt des Auftretens und – sofern möglich – Fotos oder Logdateien bereit.")
        if priority == "hoch":
            lines.append("Aufgrund der erkannten Dringlichkeit wird die Anfrage priorisiert an den technischen Support übergeben.")
    elif category == "Wartung":
        lines.append("Wir bereiten die Wartungsplanung vor. Für die Terminierung benötigen wir den gewünschten Zeitraum, die Anlagenbezeichnung sowie Informationen zu Zugangs- und Sicherheitsvorgaben vor Ort.")
    else:
        lines.append("Wir haben Ihre Anfrage fachlich eingeordnet und stellen Ihnen die angefragten Informationen beziehungsweise den passenden Ansprechpartner bereit.")
    if context:
        source_text = re.sub(r"\s+", " ", context[0]["excerpt"]).strip()[:360]
        lines.extend(["", f"Ergänzend ergibt sich aus unserer Wissensbasis folgender Hinweis: {source_text}"])
    lines.extend(["", "Freundliche Grüße", "Ihr Service-Team"])
    return "\n".join(lines)


def _extract_json(text: str) -> dict:
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    candidate = fenced.group(1) if fenced else text[text.find("{"):text.rfind("}") + 1]
    if not candidate:
        raise ValueError("LiteLLM-Antwort enthält kein JSON-Objekt")
    return json.loads(candidate)


def analyze(settings, customer_name: str, subject: str, request_text: str, documents: list[dict], inventory: list[dict]) -> tuple[AnalysisResult, list[dict], str, str]:
    combined = f"{subject}\n{request_text}"
    category, priority = classify(combined)
    spare_part_ref = detect_spare_part_ref(combined, inventory) if category == "Ersatzteil" else ""
    inventory_status, inventory_detail = lookup_inventory(spare_part_ref, inventory)
    context = retrieve_context(combined, documents)
    fallback = standard_response(customer_name, category, priority, request_text, spare_part_ref, inventory_status, inventory_detail, context)
    direct_solution = category in {"Ersatzteil", "Anfrage"} and priority != "hoch"
    if not settings.litellm_api_key:
        return AnalysisResult(category, priority, spare_part_ref, fallback, "Regelbasiert + lokales RAG", "LITELLM_API_KEY ist nicht konfiguriert.", direct_solution), context, inventory_status, inventory_detail
    prompt = {
        "model": settings.litellm_model,
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": "Du erstellst prüfbare deutsche Serviceantworten. Antworte nur als JSON mit category, priority, response_text, direct_solution. Zulässige Kategorien: Ersatzteil, Störung, Wartung, Anfrage. Prioritäten: hoch, normal, niedrig. Erfinde keine Bestände, Termine oder erledigten Aktionen."},
            {"role": "user", "content": json.dumps({"customer": customer_name, "subject": subject, "request": request_text, "rule_classification": category, "rule_priority": priority, "spare_part_ref": spare_part_ref, "inventory_status": inventory_status, "inventory_detail": inventory_detail, "rag_context": context}, ensure_ascii=False)},
        ],
    }
    try:
        http_request = request.Request(
            f"{settings.litellm_base_url}/v1/chat/completions",
            data=json.dumps(prompt).encode(),
            headers={"Authorization": f"Bearer {settings.litellm_api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        with request.urlopen(http_request, timeout=40) as response:
            response_data = json.loads(response.read().decode())
        parsed = _extract_json(response_data["choices"][0]["message"]["content"])
        llm_category = parsed.get("category") if parsed.get("category") in CATEGORIES else category
        llm_priority = parsed.get("priority") if parsed.get("priority") in PRIORITIES else priority
        response_text = str(parsed.get("response_text") or fallback).strip()
        if not response_text:
            raise ValueError("Leerer Antwortentwurf")
        return AnalysisResult(llm_category, llm_priority, spare_part_ref, response_text, "LiteLLM + lokales RAG", "", bool(parsed.get("direct_solution", direct_solution))), context, inventory_status, inventory_detail
    except (error.URLError, error.HTTPError, TimeoutError, KeyError, ValueError, json.JSONDecodeError) as exc:
        warning = f"LiteLLM nicht verfügbar: {str(exc)[:300]}"
        return AnalysisResult(category, priority, spare_part_ref, fallback, "Regelbasiert + lokales RAG", warning, direct_solution), context, inventory_status, inventory_detail


def parse_inventory(text: str, source_name: str) -> list[dict]:
    aliases = {
        "sku": {"sku", "artikelnummer", "artikel nr", "artikelnr", "materialnummer", "teilenummer"},
        "description": {"bezeichnung", "beschreibung", "artikel", "material", "description"},
        "stock": {"bestand", "lagerbestand", "menge", "stock", "quantity"},
        "unit": {"einheit", "unit", "mengeneinheit"},
    }
    header: dict[str, int] | None = None
    items: list[dict] = []
    for line in (line for line in text.splitlines() if line.strip()):
        cells = [cell.strip() for cell in line.split("|")]
        mapped: dict[str, int] = {}
        for index, cell in enumerate(cells):
            normalized = normalize(cell)
            for key, values in aliases.items():
                if normalized in values:
                    mapped[key] = index
        if {"sku", "description", "stock"} <= mapped.keys():
            header = mapped
            continue
        if not header or max(header.values()) >= len(cells):
            continue
        sku = cells[header["sku"]].strip()
        description = cells[header["description"]].strip()
        number = re.search(r"-?\d+(?:[.,]\d+)?", cells[header["stock"]])
        if not sku or not description or not number:
            continue
        items.append({"sku": sku.upper(), "description": description, "stock": float(number.group(0).replace(",", ".")), "unit": cells[header["unit"]].strip() if "unit" in header and header["unit"] < len(cells) else "Stk.", "source_name": source_name})
    return items
