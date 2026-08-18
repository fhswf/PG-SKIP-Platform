from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from urllib import error, request

from .config import Settings


LOGGER = logging.getLogger(__name__)
MAX_CHUNK_CHARS = 8_000
REQUIREMENT_CATEGORIES = (
    "Material",
    "Kaufmännische Anforderung",
    "Kundenseitige Leistungen",
)
CUSTOMER_CATEGORY_MARKERS = (
    "kundenseitig", "bauseitig", "beistell", "bereitgestellt", "bereitzustellen",
    "vom kunden", "durch den kunden", "mitwirkung des kunden",
)
COMMERCIAL_CATEGORY_MARKERS = (
    "angebot", "budget", "preis", "kosten", "eur", "chf", "usd", "zahlung",
    "gewährleistung", "garantie", "frist", "termin", "lieferdatum", "frei werk",
)


@dataclass(frozen=True)
class AnalysisResult:
    requirements: list[dict]
    mode: str
    warning: str | None = None


def classify_category(text: str, proposed_category: object = "") -> str:
    lowered = text.lower()
    proposed = str(proposed_category).strip()
    if proposed in REQUIREMENT_CATEGORIES:
        return proposed
    if any(marker in lowered for marker in CUSTOMER_CATEGORY_MARKERS):
        return "Kundenseitige Leistungen"
    if any(marker in lowered for marker in COMMERCIAL_CATEGORY_MARKERS) or "€" in lowered:
        return "Kaufmännische Anforderung"
    return "Material"


def heuristic_requirements(documents: list[dict]) -> list[dict]:
    results: list[dict] = []
    normative = re.compile(r"\b(muss|soll|benötigt|erforderlich|darf\s+nicht|nicht\s+überschreiten|kundenseitig)\b", re.I)
    dated = re.compile(r"\b(liefertermin|termin|frist)\b.*\b(ist|am|bis|spätestens|innerhalb)\b", re.I)
    table_row = re.compile(r"^\s*\d+\s*\|")
    for document in documents:
        lines = [line.strip(" -•\t") for line in document["text"].splitlines() if len(line.strip()) >= 12]
        selected = [
            (index, line)
            for index, line in enumerate(lines, 1)
            if normative.search(line) or dated.search(line) or table_row.search(line)
        ] or list(enumerate(lines[:8], 1))
        for line_number, line in selected[:50]:
            results.append({
                "document_id": document["id"],
                "category": classify_category(line),
                "text": line[:2000],
                "source_locator": f"{document['name']}, Zeile {line_number}",
                "confidence": 0.55,
                "kind": "Anforderung",
            })
    return results


def _fallback(documents: list[dict], warning: str) -> AnalysisResult:
    LOGGER.warning("LiteLLM-Analyse nicht verfügbar; regelbasierter Fallback: %s", warning)
    return AnalysisResult(heuristic_requirements(documents), "Regelbasiert", warning)


def _parse_json_array(content: str) -> list:
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\[", content):
        try:
            parsed, _ = decoder.raw_decode(content[match.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, list):
            return parsed
    raise ValueError("LiteLLM-Antwort enthält kein JSON-Array.")


def _resolve_document_id(value: object, documents: list[dict]) -> int | None:
    known_ids = {int(document["id"]) for document in documents}
    try:
        numeric_id = int(str(value).strip())
    except (TypeError, ValueError):
        numeric_id = None
    if numeric_id in known_ids:
        return numeric_id

    normalized_name = str(value or "").strip().casefold()
    for document in documents:
        if str(document["name"]).strip().casefold() == normalized_name:
            return int(document["id"])
    return None


def _normalize_requirements(parsed: list, documents: list[dict]) -> list[dict]:
    requirements: list[dict] = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        document_id = _resolve_document_id(item.get("document_id"), documents)
        text = str(item.get("text", "")).strip()
        if document_id is None or not text:
            continue
        raw_confidence = item.get("confidence", 0.5)
        try:
            confidence_text = str(raw_confidence).strip()
            confidence = float(confidence_text.removesuffix("%"))
            if confidence_text.endswith("%"):
                confidence /= 100
        except (TypeError, ValueError):
            confidence = 0.5
        requirements.append({
            "document_id": document_id,
            "category": classify_category(text, item.get("category", "")),
            "text": text[:2000],
            "source_locator": str(item.get("source_locator", "Quelle unbekannt"))[:500],
            "confidence": max(0.0, min(1.0, confidence)),
            "kind": str(item.get("kind", "Anforderung"))[:100],
        })
    return requirements


def _document_chunks(document: dict) -> list[str]:
    numbered_lines = [
        f"ZEILE {line_number}: {line.strip()}"
        for line_number, line in enumerate(document["text"].splitlines(), 1)
        if line.strip()
    ]
    chunks: list[str] = []
    current: list[str] = []
    current_length = 0
    for line in numbered_lines:
        if current and current_length + len(line) + 1 > MAX_CHUNK_CHARS:
            chunks.append("\n".join(current))
            current = []
            current_length = 0
        current.append(line)
        current_length += len(line) + 1
    if current:
        chunks.append("\n".join(current))
    return chunks


def _request_chunk(settings: Settings, document: dict, chunk: str) -> list[dict]:
    prompt = (
        "Prüfe jede einzelne nummerierte Zeile und extrahiere ALLE prüfbaren Kundenanforderungen. "
        "Dazu zählen Muss-/Soll-Vorgaben, Grenzwerte, Mengen, Termine, Materialvorgaben, "
        "Dokumentationspflichten, kundenseitige Leistungen und offene Klärungspunkte. "
        "Fasse unterschiedliche Anforderungen niemals zusammen. Tabellenzeilen können jeweils "
        "eine eigene Anforderung sein; reine Überschriften sind keine Anforderungen. "
        "Antworte ausschließlich als JSON-Array mit document_id, category, text, source_locator, "
        "confidence (0..1), kind. Verwende für document_id ausschließlich die numerische ID "
        f"{document['id']}. category darf ausschließlich 'Material', 'Kaufmännische Anforderung' "
        "oder 'Kundenseitige Leistungen' sein. Technische, funktionale, Sicherheits-, "
        "Dokumentations- und Komponentenvorgaben gehören zu 'Material'. Preise, Fristen, Termine, "
        "Zahlungs- und Gewährleistungsbedingungen gehören zu 'Kaufmännische Anforderung'. "
        "Vom Kunden bereitzustellende Leistungen gehören zu 'Kundenseitige Leistungen'. "
        "source_locator muss Dateiname und ZEILE enthalten. Erfinde nichts.\n\n"
        f"DOKUMENT-ID {document['id']}\nDATEI {document['name']}\n{chunk}"
    )
    payload = json.dumps({
        "model": settings.litellm_model,
        "temperature": 0.1,
        "max_tokens": 4096,
        "messages": [{"role": "user", "content": prompt}],
    }).encode()
    http_request = request.Request(
        f"{settings.litellm_base_url}/v1/chat/completions",
        data=payload,
        headers={"Authorization": f"Bearer {settings.litellm_api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with request.urlopen(http_request, timeout=90) as response:
            content = json.loads(response.read())["choices"][0]["message"]["content"]
        parsed = _parse_json_array(content)
        requirements = _normalize_requirements(parsed, [document])
        if not requirements:
            raise ValueError("LiteLLM hat keine verwendbaren Anforderungen geliefert.")
        return requirements
    except error.HTTPError as exc:
        response_text = exc.read(500).decode("utf-8", errors="replace").strip()
        detail = f"LiteLLM HTTP {exc.code}"
        if response_text:
            detail = f"{detail}: {response_text}"
        raise RuntimeError(detail[:700]) from exc
    except error.URLError as exc:
        raise RuntimeError(f"LiteLLM-Verbindung fehlgeschlagen: {exc.reason}") from exc
    except TimeoutError:
        raise RuntimeError("Zeitüberschreitung bei der LiteLLM-Anfrage.") from None
    except (KeyError, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Ungültige LiteLLM-Antwort: {exc}") from exc


def _normalized_text(value: str) -> str:
    return re.sub(r"[^a-z0-9äöüß]+", " ", value.casefold()).strip()


def _is_duplicate(candidate: dict, requirements: list[dict]) -> bool:
    candidate_text = _normalized_text(candidate["text"])
    for requirement in requirements:
        if requirement["document_id"] != candidate["document_id"]:
            continue
        existing_text = _normalized_text(requirement["text"])
        if candidate_text in existing_text or existing_text in candidate_text:
            return True
        if SequenceMatcher(None, candidate_text, existing_text).ratio() >= 0.72:
            return True
    return False


def analyze_requirements(settings: Settings, documents: list[dict]) -> AnalysisResult:
    if not settings.litellm_api_key:
        return _fallback(documents, "LITELLM_API_KEY ist nicht konfiguriert.")

    requirements: list[dict] = []
    errors: list[str] = []
    successful_chunks = 0
    for document in documents:
        for chunk_number, chunk in enumerate(_document_chunks(document), 1):
            try:
                chunk_requirements = _request_chunk(settings, document, chunk)
                successful_chunks += 1
                for requirement in chunk_requirements:
                    if not _is_duplicate(requirement, requirements):
                        requirements.append(requirement)
            except RuntimeError as exc:
                errors.append(f"{document['name']} (Abschnitt {chunk_number}): {exc}")

    added_by_rules = 0
    for candidate in heuristic_requirements(documents):
        if not _is_duplicate(candidate, requirements):
            requirements.append(candidate)
            added_by_rules += 1

    if not successful_chunks:
        warning = "; ".join(errors)[:700] or "Keine LiteLLM-Analyse wurde ausgeführt."
        return AnalysisResult(requirements, "Regelbasiert", warning)

    notices: list[str] = []
    if added_by_rules:
        notices.append(f"Vollständigkeitsprüfung hat {added_by_rules} möglicherweise ausgelassene Anforderungen ergänzt.")
    if errors:
        notices.append(f"{len(errors)} Dokumentabschnitt(e) konnten nicht mit LiteLLM analysiert werden.")
    mode = "LiteLLM + Regelprüfung" if added_by_rules or errors else "LiteLLM"
    return AnalysisResult(requirements, mode, " ".join(notices) or None)
