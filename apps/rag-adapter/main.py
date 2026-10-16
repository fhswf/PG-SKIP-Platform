import json
import os
import time
import uuid
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from source_api import router as source_router


app = FastAPI(title="PG-SKIP RAG Adapter", version="1.0.0")

app.include_router(source_router)



LANGFLOW_URL = os.getenv(
    "LANGFLOW_URL",
    "http://langflow.platform-system.svc.cluster.local:7860",
).rstrip("/")
LANGFLOW_FLOW_ID = os.getenv("LANGFLOW_FLOW_ID", "")
LANGFLOW_API_KEY = os.getenv("LANGFLOW_API_KEY", "")
REQUEST_TIMEOUT = float(os.getenv("REQUEST_TIMEOUT", "180"))


class Message(BaseModel):
    role: str
    content: Any


class ChatRequest(BaseModel):
    model: str = "pg-skip-rag"
    messages: list[Message]
    stream: bool = False
    temperature: float | None = None


def get_last_user_message(messages: list[Message]) -> str:
    for message in reversed(messages):
        if message.role == "user":
            if isinstance(message.content, str):
                return message.content
            if isinstance(message.content, list):
                # Vereinfachte Unterstützung für Text-Inhalte
                return " ".join(
                    str(item.get("text", ""))
                    for item in message.content
                    if isinstance(item, dict)
                    and item.get("type") == "text"
                )
    raise HTTPException(
        status_code=400,
        detail="Keine Nutzernachricht im Chat gefunden.",
    )


def extract_text(value: Any) -> str:
    """Extrahiert Text aus typischen Langflow-RunResponse-Strukturen."""
    if isinstance(value, str):
        return value

    if isinstance(value, list):
        for item in reversed(value):
            result = extract_text(item)
            if result:
                return result
        return ""

    if isinstance(value, dict):
        # Bevorzugte Felder einer Chat-Output-Antwort
        for key in ("text", "message", "output", "content"):
            if key in value:
                result = extract_text(value[key])
                if result:
                    return result

        # Häufige Langflow-Struktur: outputs -> outputs -> results
        for key in ("outputs", "results", "messages", "data"):
            if key in value:
                result = extract_text(value[key])
                if result:
                    return result

    return ""


async def run_langflow(question: str, session_id: str) -> str:
    if not LANGFLOW_FLOW_ID:
        raise HTTPException(
            status_code=503,
            detail="LANGFLOW_FLOW_ID ist noch nicht konfiguriert.",
        )

    headers = {"Content-Type": "application/json"}
    if LANGFLOW_API_KEY:
        headers["x-api-key"] = LANGFLOW_API_KEY

    payload = {
        "input_value": question,
        "input_type": "chat",
        "output_type": "chat",
        "session_id": session_id,
    }

    url = f"{LANGFLOW_URL}/api/v1/run/{LANGFLOW_FLOW_ID}"

    try:
        async with httpx.AsyncClient(
            timeout=REQUEST_TIMEOUT
        ) as client:
            response = await client.post(
                url,
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502,
            detail=(
                f"Langflow meldet HTTP "
                f"{exc.response.status_code}: "
                f"{exc.response.text[:1000]}"
            ),
        ) from exc
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Langflow ist nicht erreichbar: {exc}",
        ) from exc

    answer = extract_text(data)
    if not answer:
        raise HTTPException(
            status_code=502,
            detail=(
                "Keine Textantwort in der Langflow-Antwort gefunden. "
                "Prüfe den Chat-Output deines Flows."
            ),
        )

    return answer


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "pg-skip-rag-adapter",
        "flow_configured": bool(LANGFLOW_FLOW_ID),
    }


@app.get("/v1/models")
async def models():
    return {
        "object": "list",
        "data": [
            {
                "id": "pg-skip-rag",
                "object": "model",
                "created": int(time.time()),
                "owned_by": "pg-skip",
            }
        ],
    }


@app.post("/v1/chat/completions")
async def chat_completions(request: ChatRequest):
    question = get_last_user_message(request.messages)
    session_id = str(uuid.uuid4())

    answer = await run_langflow(question, session_id)

    completion_id = f"chatcmpl-{uuid.uuid4().hex}"
    created = int(time.time())

    if not request.stream:
        return {
            "id": completion_id,
            "object": "chat.completion",
            "created": created,
            "model": "pg-skip-rag",
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": answer,
                    },
                    "finish_reason": "stop",
                }
            ],
        }

    async def event_stream():
        chunk = {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": "pg-skip-rag",
            "choices": [
                {
                    "index": 0,
                    "delta": {"role": "assistant", "content": answer},
                    "finish_reason": None,
                }
            ],
        }
        yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"

        final_chunk = {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": "pg-skip-rag",
            "choices": [
                {
                    "index": 0,
                    "delta": {},
                    "finish_reason": "stop",
                }
            ],
        }
        yield f"data: {json.dumps(final_chunk)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
