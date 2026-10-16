from __future__ import annotations

import hashlib
import os
import re
from typing import Any

from qdrant_client import QdrantClient, models
from sentence_transformers import SentenceTransformer

QDRANT_URL = os.getenv(
    "QDRANT_URL",
    "http://qdrant.platform-system.svc.cluster.local:6333",
)
EMBEDDING_MODEL = os.getenv(
    "EMBEDDING_MODEL",
    "intfloat/multilingual-e5-base",
)
VECTOR_SIZE = 768

_client = None
_model = None


def _get_client():
    global _client
    if _client is None:
        _client = QdrantClient(url=QDRANT_URL, timeout=30)
    return _client


def _get_model():
    global _model
    if _model is None:
        _model = SentenceTransformer(EMBEDDING_MODEL)
    return _model


def collection_name(deployment_id: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9_-]", "-", deployment_id).strip("-")
    suffix = hashlib.sha256(deployment_id.encode()).hexdigest()[:12]
    return f"rag-{(normalized or 'deployment')[:40]}-{suffix}"


def ensure_collection(deployment_id: str) -> str:
    name = collection_name(deployment_id)
    client = _get_client()
    if not client.collection_exists(name):
        client.create_collection(
            collection_name=name,
            vectors_config=models.VectorParams(
                size=VECTOR_SIZE,
                distance=models.Distance.COSINE,
            ),
        )
    return name


def index_text(
    deployment_id: str,
    source_id: str,
    text: str,
    *,
    source_name: str,
    source_type: str = "document",
    metadata: dict[str, Any] | None = None,
    chunk_size: int = 1000,
    overlap: int = 150,
) -> int:
    from document_processing import split_text

    chunks = split_text(text, chunk_size=chunk_size, overlap=overlap)
    if not chunks:
        return 0

    name = ensure_collection(deployment_id)
    vectors = _get_model().encode(
        [f"passage: {chunk}" for chunk in chunks],
        normalize_embeddings=True,
        convert_to_numpy=True,
    )

    points = []
    for index, (chunk, vector) in enumerate(zip(chunks, vectors)):
        point_id = hashlib.sha256(
            f"{deployment_id}:{source_id}:{index}".encode()
        ).hexdigest()[:32]
        points.append(
            models.PointStruct(
                id=point_id,
                vector=vector.tolist(),
                payload={
                    "deployment_id": deployment_id,
                    "source_id": source_id,
                    "source_name": source_name,
                    "source_type": source_type,
                    "chunk_index": index,
                    "text": chunk,
                    **(metadata or {}),
                },
            )
        )

    _get_client().upsert(collection_name=name, points=points, wait=True)
    return len(points)


def delete_source(deployment_id: str, source_id: str) -> None:
    name = collection_name(deployment_id)
    client = _get_client()
    if not client.collection_exists(name):
        return

    client.delete(
        collection_name=name,
        points_selector=models.FilterSelector(
            filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="deployment_id",
                        match=models.MatchValue(value=deployment_id),
                    ),
                    models.FieldCondition(
                        key="source_id",
                        match=models.MatchValue(value=source_id),
                    ),
                ]
            )
        ),
        wait=True,
    )


def delete_deployment_collection(deployment_id: str) -> None:
    name = collection_name(deployment_id)
    client = _get_client()
    if client.collection_exists(name):
        client.delete_collection(collection_name=name)


def search_text(
    deployment_id: str,
    query: str,
    limit: int = 5,
) -> list[dict[str, Any]]:
    name = collection_name(deployment_id)
    client = _get_client()
    if not client.collection_exists(name):
        return []

    vector = _get_model().encode(
        f"query: {query}",
        normalize_embeddings=True,
        convert_to_numpy=True,
    )
    results = client.query_points(
        collection_name=name,
        query=vector.tolist(),
        limit=max(1, min(limit, 20)),
        with_payload=True,
    )
    return [
        {
            "text": point.payload.get("text", ""),
            "score": point.score,
            "source_id": point.payload.get("source_id"),
            "source_name": point.payload.get("source_name"),
            "source_type": point.payload.get("source_type"),
        }
        for point in results.points
    ]
