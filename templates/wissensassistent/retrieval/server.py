import json
import logging
import os
import re
import time
import uuid
from collections.abc import Iterator
from contextlib import asynccontextmanager
from enum import StrEnum
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from llama_index.core import VectorStoreIndex
from llama_index.core.base.embeddings.base import BaseEmbedding
from llama_index.core.chat_engine import CondensePlusContextChatEngine
from llama_index.core.llms import LLM, ChatMessage
from llama_index.core.schema import NodeWithScore
from llama_index.core.vector_stores.types import BasePydanticVectorStore
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

logger = logging.getLogger(__name__)


class EmbedProvider(StrEnum):
    LITELLM = "litellm"
    MISTRAL = "mistral"
    OLLAMA = "ollama"


class LLMProvider(StrEnum):
    LITELLM = "litellm"
    MISTRAL = "mistral"
    OLLAMA = "ollama"


class VectorStoreProvider(StrEnum):
    QDRANT = "qdrant"
    PGVECTOR = "pgvector"


DEFAULT_EMBED_MODELS: dict[EmbedProvider, str] = {
    EmbedProvider.MISTRAL: "mistral-embed",
    EmbedProvider.OLLAMA: "nomic-embed-text",
}


DEFAULT_LLM_MODELS: dict[LLMProvider, str] = {
    LLMProvider.MISTRAL: "mistral-small-latest",
    LLMProvider.OLLAMA: "llama3.2",
}


DEFAULT_OLLAMA_URL = "http://localhost:11434"


PG_IDENTIFIER = re.compile(r"[a-z_][a-z0-9_]*")


PG_HNSW_KWARGS = {
    "hnsw_m": 16,
    "hnsw_ef_construction": 64,
    "hnsw_ef_search": 40,
    "hnsw_dist_method": "vector_cosine_ops",
}


def config_file() -> Path:
    return Path(os.environ.get("CONFIG_FILE", "config.yaml"))


def log_config_file() -> None:
    path = config_file()
    if path.is_file():
        logger.info(f"Config file: {path.resolve()}")
    else:
        logger.warning(f"Config file not found: {path.resolve()}")


class EmbeddingConfig(BaseModel):
    provider: EmbedProvider = EmbedProvider.LITELLM
    model: str | None = None
    api_key: SecretStr | None = None
    api_base: str | None = None
    dimensions: int | None = Field(None, gt=0)


class LLMConfig(BaseModel):
    provider: LLMProvider = LLMProvider.LITELLM
    model: str | None = None
    api_key: SecretStr | None = None
    api_base: str | None = None
    # Only used for litellm models whose size the library does not know.
    context_window: int = Field(32000, gt=0)


class QdrantConfig(BaseModel):
    url: str | None = None


class PgVectorConfig(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    host: str | None = None
    port: int = 5432
    database: str | None = None
    user: str | None = None
    password: SecretStr | None = None
    schema_name: str = Field("public", alias="schema")


class VectorStoreConfig(BaseModel):
    provider: VectorStoreProvider = VectorStoreProvider.QDRANT
    collection: str = "docs"
    qdrant: QdrantConfig = Field(default_factory=QdrantConfig)
    pgvector: PgVectorConfig = Field(default_factory=PgVectorConfig)


class RetrievalSection(BaseModel):
    top_k: int = Field(5, gt=0)
    model_id: str = "rag-agent"
    system_prompt: str = ""


class RetrievalConfig(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    mistral_api_key: SecretStr | None = None
    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    vector_store: VectorStoreConfig = Field(default_factory=VectorStoreConfig)
    retrieval: RetrievalSection = Field(default_factory=RetrievalSection)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            YamlConfigSettingsSource(settings_cls, yaml_file=config_file()),
        )

    @model_validator(mode="after")
    def _check_vector_store(self) -> "RetrievalConfig":
        store = self.vector_store
        if store.provider is VectorStoreProvider.QDRANT:
            if not store.qdrant.url:
                raise ValueError(
                    "vector_store.qdrant.url is required for the qdrant provider"
                )
            return self

        pg = store.pgvector
        missing = [
            name
            for name in ("host", "database", "user", "password")
            if not getattr(pg, name)
        ]
        if missing:
            keys = ", ".join(f"vector_store.pgvector.{name}" for name in missing)
            raise ValueError(f"{keys} required for the pgvector provider")
        for key, value in (
            ("vector_store.collection", store.collection),
            ("vector_store.pgvector.schema", pg.schema_name),
        ):
            if not PG_IDENTIFIER.fullmatch(value):
                raise ValueError(
                    f"{key} must be a lowercase identifier "
                    "(letters, digits, underscore) for the pgvector provider"
                )
        return self

    @model_validator(mode="after")
    def _check_embedding(self) -> "RetrievalConfig":
        embedding = self.embedding
        if not embedding.api_key:
            embedding.api_key = self.mistral_api_key
        if not embedding.model:
            embedding.model = DEFAULT_EMBED_MODELS.get(embedding.provider)
        if not embedding.model:
            raise ValueError(
                f"embedding.model is required for the {embedding.provider.value} provider"
            )
        if embedding.provider is EmbedProvider.MISTRAL and not embedding.api_key:
            raise ValueError(
                "embedding.api_key (or MISTRAL_API_KEY) is required for the mistral provider"
            )
        return self

    @model_validator(mode="after")
    def _check_llm(self) -> "RetrievalConfig":
        llm = self.llm
        if not llm.api_key:
            llm.api_key = self.mistral_api_key
        if not llm.model:
            llm.model = DEFAULT_LLM_MODELS.get(llm.provider)
        if not llm.model:
            raise ValueError(
                f"llm.model is required for the {llm.provider.value} provider"
            )
        if llm.provider is LLMProvider.MISTRAL and not llm.api_key:
            raise ValueError(
                "llm.api_key (or MISTRAL_API_KEY) is required for the mistral provider"
            )
        return self


def get_embed_model(config: RetrievalConfig) -> BaseEmbedding:
    embedding = config.embedding
    api_key = embedding.api_key.get_secret_value() if embedding.api_key else None

    match embedding.provider:
        case EmbedProvider.LITELLM:
            from llama_index.embeddings.litellm import LiteLLMEmbedding

            return LiteLLMEmbedding(
                model_name=embedding.model,
                api_key=api_key,
                api_base=embedding.api_base,
            )

        case EmbedProvider.MISTRAL:
            from llama_index.embeddings.mistralai import MistralAIEmbedding

            return MistralAIEmbedding(model_name=embedding.model, api_key=api_key)

        case EmbedProvider.OLLAMA:
            from llama_index.embeddings.ollama import OllamaEmbedding

            return OllamaEmbedding(
                model_name=embedding.model,
                base_url=embedding.api_base or DEFAULT_OLLAMA_URL,
            )

        case _:
            raise ValueError(f"Unknown embedding.provider: {embedding.provider!r}")


def get_llm(config: RetrievalConfig) -> LLM:
    llm = config.llm
    api_key = llm.api_key.get_secret_value() if llm.api_key else None

    match llm.provider:
        case LLMProvider.LITELLM:
            from llama_index.core.llms import LLMMetadata
            from llama_index.llms.litellm import LiteLLM

            class GatewayLLM(LiteLLM):
                @property
                def metadata(self) -> LLMMetadata:
                    try:
                        return super().metadata
                    except ValueError:
                        # Model names of a gateway are unknown to the library.
                        return LLMMetadata(
                            context_window=llm.context_window,
                            num_output=self.max_tokens or -1,
                            is_chat_model=True,
                            model_name=self.model,
                        )

            return GatewayLLM(
                model=llm.model,
                api_key=api_key,
                api_base=llm.api_base,
            )

        case LLMProvider.MISTRAL:
            from llama_index.llms.mistralai import MistralAI

            return MistralAI(model=llm.model, api_key=api_key)

        case LLMProvider.OLLAMA:
            from llama_index.llms.ollama import Ollama

            return Ollama(
                model=llm.model,
                base_url=llm.api_base or DEFAULT_OLLAMA_URL,
            )

        case _:
            raise ValueError(f"Unknown llm.provider: {llm.provider!r}")


def get_embed_dim(config: RetrievalConfig, embed_model: BaseEmbedding) -> int:
    if config.embedding.dimensions:
        return config.embedding.dimensions
    dim = len(embed_model.get_text_embedding("dimension probe"))
    logger.info(f"Detected embedding dimension: {dim}")
    return dim


def get_pgvector_store(config: RetrievalConfig, embed_model: BaseEmbedding):
    from llama_index.vector_stores.postgres import PGVectorStore

    store = config.vector_store
    pg = store.pgvector
    return PGVectorStore.from_params(
        host=pg.host,
        port=str(pg.port),
        database=pg.database,
        user=pg.user,
        password=pg.password.get_secret_value(),
        table_name=store.collection,
        schema_name=pg.schema_name,
        embed_dim=get_embed_dim(config, embed_model),
        hnsw_kwargs=PG_HNSW_KWARGS,
    )


def get_vector_store(
    config: RetrievalConfig, embed_model: BaseEmbedding
) -> BasePydanticVectorStore:
    store = config.vector_store

    match store.provider:
        case VectorStoreProvider.QDRANT:
            import qdrant_client
            from llama_index.vector_stores.qdrant import QdrantVectorStore

            return QdrantVectorStore(
                client=qdrant_client.QdrantClient(url=store.qdrant.url),
                collection_name=store.collection,
            )

        case VectorStoreProvider.PGVECTOR:
            return get_pgvector_store(config, embed_model)

        case _:
            raise ValueError(f"Unknown vector_store.provider: {store.provider!r}")


def create_index(config: RetrievalConfig) -> VectorStoreIndex:
    embed_model = get_embed_model(config)
    return VectorStoreIndex.from_vector_store(
        get_vector_store(config, embed_model),
        embed_model=embed_model,
    )


class Message(BaseModel):
    role: str
    content: str | list[dict[str, Any]] | None = None

    def text(self) -> str:
        if isinstance(self.content, str):
            return self.content
        if isinstance(self.content, list):
            return "".join(
                part.get("text", "")
                for part in self.content
                if part.get("type") == "text"
            )
        return ""


class ChatCompletionRequest(BaseModel):
    model: str | None = None
    messages: list[Message]
    stream: bool = False


class RagState:
    config: RetrievalConfig
    index: VectorStoreIndex | None = None
    llm: LLM


state = RagState()


def collection_exists(config: RetrievalConfig) -> bool:
    store = config.vector_store
    if store.provider is not VectorStoreProvider.QDRANT:
        return True
    import qdrant_client

    return qdrant_client.QdrantClient(url=store.qdrant.url).collection_exists(
        store.collection
    )


def get_index() -> VectorStoreIndex:
    """Opens the index on first use after the ingestion has created it.

    The Qdrant store reads the vector layout only once. Opened before the first
    ingestion it would assume a wrong layout and never recover.
    """
    if state.index is None:
        if not collection_exists(state.config):
            raise HTTPException(
                status_code=503,
                detail="Die Dokumente werden noch eingelesen. Bitte später erneut versuchen.",
            )
        state.index = create_index(state.config)
    return state.index


@asynccontextmanager
async def lifespan(app: FastAPI):
    log_config_file()
    state.config = RetrievalConfig()
    logger.info(
        f"Embedding provider: {state.config.embedding.provider.value}, "
        f"model: {state.config.embedding.model}"
    )
    logger.info(
        f"LLM provider: {state.config.llm.provider.value}, "
        f"model: {state.config.llm.model}"
    )
    state.llm = get_llm(state.config)
    logger.info(
        f"Serving {state.config.vector_store.provider.value} "
        f"collection '{state.config.vector_store.collection}'"
    )
    yield


app = FastAPI(title="RAG retrieval", lifespan=lifespan)


def build_chat_engine(
    messages: list[Message],
) -> tuple[CondensePlusContextChatEngine, str]:
    # The configured prompt always applies; system messages of the client come after it.
    prompts = [state.config.retrieval.system_prompt]
    prompts += [m.text() for m in messages if m.role == "system"]
    system_prompt = "\n\n".join(prompt for prompt in prompts if prompt.strip())
    conversation = [m for m in messages if m.role in ("user", "assistant")]
    if not conversation or conversation[-1].role != "user":
        raise HTTPException(
            status_code=400, detail="The last message must be a user message"
        )

    question = conversation[-1].text()
    history = [ChatMessage(role=m.role, content=m.text()) for m in conversation[:-1]]

    engine = CondensePlusContextChatEngine.from_defaults(
        retriever=get_index().as_retriever(
            similarity_top_k=state.config.retrieval.top_k
        ),
        llm=state.llm,
        chat_history=history,
        system_prompt=system_prompt or None,
    )
    return engine, question


def format_sources(nodes: list[NodeWithScore]) -> str:
    sources: list[str] = []
    for node in nodes:
        name = node.metadata.get("file_name", "unknown")
        page = node.metadata.get("page_label")
        source = f"{name}, p. {page}" if page else name
        if source not in sources:
            sources.append(source)
    if not sources:
        return ""
    return "\n\nSources:\n" + "\n".join(f"- {source}" for source in sources)


def completion_chunk(
    completion_id: str,
    created: int,
    delta: dict[str, str],
    finish_reason: str | None = None,
) -> str:
    payload = {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": state.config.retrieval.model_id,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
    }
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def stream_completion(
    engine: CondensePlusContextChatEngine,
    question: str,
    completion_id: str,
    created: int,
) -> Iterator[str]:
    yield completion_chunk(completion_id, created, {"role": "assistant", "content": ""})
    try:
        response = engine.stream_chat(question)
        for token in response.response_gen:
            yield completion_chunk(completion_id, created, {"content": token})
        sources = format_sources(response.source_nodes)
        if sources:
            yield completion_chunk(completion_id, created, {"content": sources})
    except Exception as e:
        logger.exception("Chat completion failed")
        yield completion_chunk(completion_id, created, {"content": f"\n\nError: {e}"})
    yield completion_chunk(completion_id, created, {}, finish_reason="stop")
    yield "data: [DONE]\n\n"


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/models")
def list_models() -> dict[str, Any]:
    return {
        "object": "list",
        "data": [
            {
                "id": state.config.retrieval.model_id,
                "object": "model",
                "created": 0,
                "owned_by": "wissensassistent",
            }
        ],
    }


@app.post("/v1/chat/completions")
def chat_completions(request: ChatCompletionRequest):
    engine, question = build_chat_engine(request.messages)
    completion_id = f"chatcmpl-{uuid.uuid4().hex}"
    created = int(time.time())

    if request.stream:
        return StreamingResponse(
            stream_completion(engine, question, completion_id, created),
            media_type="text/event-stream",
        )

    try:
        response = engine.chat(question)
    except Exception as e:
        logger.exception("Chat completion failed")
        raise HTTPException(status_code=502, detail=str(e)) from e

    content = str(response) + format_sources(response.source_nodes)
    return {
        "id": completion_id,
        "object": "chat.completion",
        "created": created,
        "model": state.config.retrieval.model_id,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }
