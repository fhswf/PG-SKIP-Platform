"""Public dataset discovery; fixed API endpoints and bounded credential-free reads."""

import json
from dataclasses import dataclass
from urllib.parse import quote, urlencode, urlsplit

from vision_workbench.core.errors import ImportValidationError
from vision_workbench.datasets.sources.huggingface import (
    normalize_huggingface_reference,
)
from vision_workbench.datasets.sources.kaggle import normalize_kaggle_reference
from vision_workbench.datasets.tar_archive import ARCHIVE_SUFFIXES
from vision_workbench.infrastructure.http.download import HTTPSDownloader
from vision_workbench.infrastructure.http.transport import DownloadLimits


@dataclass(frozen=True)
class DatasetHit:
    reference: str
    title: str
    description: str = ""
    license: str = "Unbekannt – auf der Dataset-Seite prüfen"
    thumbnail: str = ""
    version: str = ""
    gated: bool = False


def provider_from_url(value: str) -> str | None:
    """Route provider landing pages only; direct file URLs retain HTTPS semantics."""
    try:
        parsed = urlsplit(value.strip())
    except ValueError:
        return None
    if parsed.scheme != "https" or not parsed.path.startswith("/datasets/"):
        return None
    if parsed.netloc in {"kaggle.com", "www.kaggle.com"}:
        normalize_kaggle_reference(value)
        return "Kaggle"
    if parsed.netloc == "huggingface.co" and "/resolve/" not in parsed.path:
        normalize_huggingface_reference(value)
        return "Hugging Face"
    return None


def read_public(url: str, maximum: int = 2 * 1024 * 1024, timeout: int = 15) -> bytes:
    """Reuse the SSRF-resistant transport, including redirect and byte limits."""
    output = bytearray()
    downloader = HTTPSDownloader(limits=DownloadLimits(total_timeout=timeout))
    with downloader.open(url, max_bytes=maximum) as stream:
        while block := stream.read(64 * 1024):
            output.extend(block)
    return bytes(output)


def _json(url: str):
    try:
        return json.loads(read_public(url))
    except (ValueError, OSError) as exc:
        raise ImportValidationError(
            "Die Dataset-Suche ist derzeit nicht verfügbar. URL oder Dataset-ID weiterhin direkt eingeben."
        ) from exc


def search_datasets(
    provider: str, query: str, page: int = 1, *, page_size: int = 10
) -> list[DatasetHit]:
    """Return one small public results page without starting any dataset download."""
    query = query.strip()
    if not 3 <= len(query) <= 100 or any(ord(char) < 32 for char in query):
        raise ImportValidationError(
            "Suchbegriff: 3 bis 100 Zeichen ohne Steuerzeichen."
        )
    if type(page) is not int or not 1 <= page <= 10:
        raise ImportValidationError("Ungültige Ergebnisseite.")
    if page_size not in {10, 100} or (
        page_size == 100 and (provider != "Hugging Face" or page != 1)
    ):
        raise ImportValidationError("Ungültige Seitengröße.")
    start = (page - 1) * page_size
    if provider == "Kaggle":
        # Kaggle returns 20 rows even when a smaller pageSize is requested.
        api_page = (page - 1) // 2 + 1
        start = ((page - 1) % 2) * page_size
        rows = _json(
            "https://www.kaggle.com/api/v1/datasets/list?"
            + urlencode(
                {
                    "search": query,
                    "page": api_page,
                    "pageSize": 20,
                    "sortBy": "relevance",
                }
            )
        )
    elif provider == "Hugging Face":
        rows = _json(
            "https://huggingface.co/api/datasets?"
            + urlencode({"search": query, "limit": 100, "full": "false"})
        )
    else:
        raise ImportValidationError("Unbekannter Dataset-Anbieter.")
    if not isinstance(rows, list):
        raise ImportValidationError("Ungültige Suchantwort.")
    hits = []
    for row in rows[start : start + page_size]:
        if not isinstance(row, dict):
            continue
        try:
            if provider == "Kaggle":
                ref = normalize_kaggle_reference(row.get("ref", ""))
                version = row.get("currentVersionNumber")
                version = str(version) if type(version) is int and version > 0 else ""
                hits.append(
                    DatasetHit(
                        ref,
                        str(row.get("title") or ref)[:200],
                        str(row.get("subtitle") or "")[:1000],
                        str(row.get("licenseName") or "Unbekannt")[:200],
                        str(row.get("thumbnailImageUrl") or "")[:4096],
                        version,
                    )
                )
            else:
                ref = normalize_huggingface_reference(row.get("id", ""))
                card = row.get("cardData") or {}
                if not isinstance(card, dict):
                    card = {}
                license_name = card.get("license") or next(
                    (
                        tag.removeprefix("license:")
                        for tag in row.get("tags", [])
                        if isinstance(tag, str) and tag.startswith("license:")
                    ),
                    "Unbekannt",
                )
                hits.append(
                    DatasetHit(
                        ref,
                        ref,
                        str(row.get("description") or "")[:1000],
                        str(license_name)[:200],
                        gated=bool(row.get("gated")),
                    )
                )
        except ImportValidationError:
            continue
    return hits


def huggingface_files(reference: str, revision: str = "main") -> dict:
    """Inspect repository files; Parquet is reported, never loaded or converted."""
    ref = normalize_huggingface_reference(reference)
    if not revision or len(revision) > 96:
        raise ImportValidationError("Ungültige Revision.")
    data = _json(
        f"https://huggingface.co/api/datasets/{ref}/revision/{quote(revision, safe='')}"
    )
    if not isinstance(data, dict) or not isinstance(data.get("siblings"), list):
        raise ImportValidationError("Keine Dateiliste verfügbar.")
    names = [
        item["rfilename"]
        for item in data["siblings"]
        if isinstance(item, dict) and isinstance(item.get("rfilename"), str)
    ]
    supported = [
        name
        for name in names
        if name.lower().endswith((".jpg", ".jpeg", ".png", *ARCHIVE_SUFFIXES))
    ]
    return {
        "sha": data.get("sha", ""),
        "gated": bool(data.get("gated") or data.get("private")),
        "files": names[:200],
        "file_count": len(names),
        "supported": bool(supported),
        "parquet": any(name.lower().endswith(".parquet") for name in names),
    }


def _viewer_sample(reference: str) -> str | None:
    """Use the optional Dataset Viewer only for a small illustrative image preview."""
    ref = normalize_huggingface_reference(reference)
    splits = _json(
        "https://datasets-server.huggingface.co/splits?" + urlencode({"dataset": ref})
    )
    choices = splits.get("splits", []) if isinstance(splits, dict) else []
    if not choices:
        return None
    split = choices[0]
    data = _json(
        "https://datasets-server.huggingface.co/rows?"
        + urlencode(
            {
                "dataset": ref,
                "config": split["config"],
                "split": split["split"],
                "offset": 0,
                "length": 3,
            }
        )
    )
    if not isinstance(data, dict):
        return None
    image_columns = [
        item["name"]
        for item in data.get("features", [])
        if isinstance(item.get("type"), dict) and item["type"].get("_type") == "Image"
    ]
    for entry in data.get("rows", [])[:3]:
        for column in image_columns:
            value = entry.get("row", {}).get(column)
            candidates = value if isinstance(value, list) else [value]
            for candidate in candidates:
                if isinstance(candidate, dict) and isinstance(
                    candidate.get("src"), str
                ):
                    return candidate["src"]
    return None


def dataset_page(provider: str, reference: str) -> str:
    """Build external links from validated IDs; never link arbitrary API values."""
    if provider == "Kaggle":
        ref = normalize_kaggle_reference(reference)
        return f"https://www.kaggle.com/datasets/{ref}"
    if provider == "Hugging Face":
        ref = normalize_huggingface_reference(reference)
        return f"https://huggingface.co/datasets/{ref}"
    raise ImportValidationError("Unbekannter Dataset-Anbieter.")


def huggingface_sample(reference: str) -> str | None:
    """Prefer a pinned repository photograph; fall back to the optional Viewer."""
    ref = normalize_huggingface_reference(reference)
    try:
        data = _json(f"https://huggingface.co/api/datasets/{ref}/revision/main")
        if isinstance(data, dict) and not data.get("private") and not data.get("gated"):
            sha = data.get("sha", "")
            if (
                isinstance(sha, str)
                and len(sha) == 40
                and all(c in "0123456789abcdef" for c in sha)
            ):
                images = [
                    item.get("rfilename", "")
                    for item in data.get("siblings", [])
                    if isinstance(item, dict)
                    and isinstance(item.get("rfilename"), str)
                    and item["rfilename"].lower().endswith((".jpg", ".jpeg", ".png"))
                ]
                images = [
                    name
                    for name in images
                    if not any(
                        part in {"ground_truth", "masks", "mask", ".github"}
                        for part in name.lower().split("/")
                    )
                ]
                if images:
                    name = sorted(
                        images, key=lambda name: ("mask" in name.lower(), name)
                    )[0]
                    return f"https://huggingface.co/datasets/{ref}/resolve/{sha}/{quote(name, safe='/')}"
    except (ImportValidationError, KeyError, TypeError, ValueError):
        pass
    return _viewer_sample(ref)
