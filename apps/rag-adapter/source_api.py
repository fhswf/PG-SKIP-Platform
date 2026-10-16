from __future__ import annotations

import hashlib
import os
import secrets
import uuid
from pathlib import PurePath
from typing import Any

from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile
from pydantic import BaseModel

from document_processing import SUPPORTED_EXTENSIONS, extract_document
from qdrant_store import delete_source, index_text

router = APIRouter(prefix="/v1/sources", tags=["sources"])

# Token je deployment. In Kubernetes als Secret injizieren.
# Beispiel: SOURCE_TOKEN_MAP='{"deployment-id":"long-random-token"}'
_token_map_raw = os.getenv("SOURCE_TOKEN_MAP", "{}")


def _load_token_map() -> dict[str, str]:
    import json

    try:
        data = json.loads(_token_map_raw)
    except ValueError:
        raise RuntimeError("SOURCE_TOKEN_MAP muss gültiges JSON sein.")

    if not isinstance(data, dict):
        raise RuntimeError("SOURCE_TOKEN_MAP muss ein JSON-Objekt sein.")

    return {
        str(deployment_id): str(token)
        for deployment_id, token in data.items()
        if token
    }


def _deployment_from_token(
    authorization: str | None = Header(default=None),
) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Bearer-Token erforderlich.")

    supplied = authorization.removeprefix("Bearer ").strip()
    for deployment_id, expected in _load_token_map().items():
        if secrets.compare_digest(supplied, expected):
            return deployment_id

    raise HTTPException(status_code=403, detail="Ungültige Deployment-Berechtigung.")


def _manifest_path() -> str:
    return os.getenv("SOURCE_MANIFEST_PATH", "/tmp/rag-source-manifest.json")


def _read_manifest() -> dict[str, Any]:
    import json

    path = _manifest_path()
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        raise HTTPException(status_code=500, detail="Quellenmanifest ist nicht lesbar.")


def _write_manifest(manifest: dict[str, Any]) -> None:
    import json

    path = _manifest_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    temporary = f"{path}.tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
    os.replace(temporary, path)


class SourceRecord(BaseModel):
    id: str
    name: str
    type: str
    status: str
    chunks: int = 0
    error: str | None = None


@router.get("")
def list_sources(
    deployment_id: str = Depends(_deployment_from_token),
) -> list[dict[str, Any]]:
    manifest = _read_manifest()
    return manifest.get(deployment_id, [])


@router.post("/upload", status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    deployment_id: str = Depends(_deployment_from_token),
) -> dict[str, Any]:
    filename = PurePath(file.filename or "").name
    extension = PurePath(filename).suffix.lower()

    if extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail="Erlaubt sind PDF, DOCX, TXT und Markdown.",
        )

    max_bytes = int(os.getenv("MAX_UPLOAD_BYTES", str(20 * 1024 * 1024)))
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(status_code=413, detail="Datei überschreitet das Upload-Limit.")
    if not content:
        raise HTTPException(status_code=400, detail="Die Datei ist leer.")

    source_id = str(uuid.uuid4())
    manifest = _read_manifest()
    sources = manifest.setdefault(deployment_id, [])
    record: dict[str, Any] = {
        "id": source_id,
        "name": filename,
        "type": "document",
        "status": "processing",
        "chunks": 0,
        "error": None,
    }
    sources.append(record)
    _write_manifest(manifest)

    try:
        text = extract_document(filename, content)
        count = index_text(
            deployment_id,
            source_id,
            text,
            source_name=filename,
            source_type="document",
            metadata={"file_sha256": hashlib.sha256(content).hexdigest()},
        )
        record["chunks"] = count
        record["status"] = "ready" if count else "empty"
    except Exception as exc:
        record["status"] = "error"
        record["error"] = str(exc)[:500]
        _write_manifest(manifest)
        raise HTTPException(status_code=500, detail=f"Indexierung fehlgeschlagen: {exc}")
    finally:
        await file.close()

    _write_manifest(manifest)
    return record


@router.delete("/{source_id}", status_code=204)
def remove_source(
    source_id: str,
    deployment_id: str = Depends(_deployment_from_token),
) -> None:
    manifest = _read_manifest()
    sources = manifest.get(deployment_id, [])
    record = next((item for item in sources if item.get("id") == source_id), None)
    if record is None:
        raise HTTPException(status_code=404, detail="Quelle nicht gefunden.")

    delete_source(deployment_id, source_id)
    manifest[deployment_id] = [
        item for item in sources if item.get("id") != source_id
    ]
    _write_manifest(manifest)
