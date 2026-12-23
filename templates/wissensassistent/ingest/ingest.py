import logging
import os
import re
import tempfile
from enum import StrEnum
from pathlib import Path

from llama_index.core import Document, SimpleDirectoryReader
from llama_index.core.base.embeddings.base import BaseEmbedding
from llama_index.core.ingestion import IngestionPipeline
from llama_index.core.node_parser import SentenceSplitter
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


class SourceType(StrEnum):
    FILESYSTEM = "filesystem"
    S3 = "s3"


class EmbedProvider(StrEnum):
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


class S3Config(BaseModel):
    endpoint_url: str | None = None
    region: str = "us-east-1"
    bucket: str | None = None
    prefix: str = ""
    access_key: SecretStr | None = None
    secret_key: SecretStr | None = None


class IngestSection(BaseModel):
    source_type: SourceType = SourceType.FILESYSTEM
    fs_path: str = "/data"
    s3: S3Config = Field(default_factory=S3Config)
    chunk_size: int = Field(512, gt=0)
    chunk_overlap: int = Field(50, ge=0)

    @model_validator(mode="after")
    def _check_overlap(self) -> "IngestSection":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError(
                "ingest.chunk_overlap must be smaller than ingest.chunk_size"
            )
        return self

    @model_validator(mode="after")
    def _check_s3(self) -> "IngestSection":
        if self.source_type is not SourceType.S3:
            return self
        missing = [
            f"ingest.s3.{name}"
            for name in ("bucket", "access_key", "secret_key")
            if not getattr(self.s3, name)
        ]
        if missing:
            raise ValueError(f"{', '.join(missing)} required for the s3 source")
        return self


class IngestionConfig(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    mistral_api_key: SecretStr | None = None
    embedding: EmbeddingConfig = Field(default_factory=EmbeddingConfig)
    vector_store: VectorStoreConfig = Field(default_factory=VectorStoreConfig)
    ingest: IngestSection = Field(default_factory=IngestSection)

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
    def _check_vector_store(self) -> "IngestionConfig":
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
    def _check_embedding(self) -> "IngestionConfig":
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


def get_embed_model(config: IngestionConfig) -> BaseEmbedding:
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


def read_directory(path: str | Path) -> list[Document]:
    root = Path(path).resolve()
    reader = SimpleDirectoryReader(str(root), recursive=True, filename_as_id=True)
    documents = reader.load_data()
    for document in documents:
        # The LLM sees the metadata: show the path in the source, not the local one.
        file_path = Path(document.metadata.get("file_path", ""))
        if file_path.is_relative_to(root):
            document.metadata["file_path"] = file_path.relative_to(root).as_posix()
    return documents


def get_s3_client(s3: S3Config):
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=s3.endpoint_url,
        region_name=s3.region,
        aws_access_key_id=s3.access_key.get_secret_value(),
        aws_secret_access_key=s3.secret_key.get_secret_value(),
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


def download_s3(s3: S3Config, target: Path, client=None) -> int:
    """Copies all objects below the prefix to target and returns their number.

    Hidden objects (such as the .keep folder markers) are skipped.
    """
    client = client or get_s3_client(s3)
    target = target.resolve()
    count = 0
    pages = client.get_paginator("list_objects_v2").paginate(
        Bucket=s3.bucket, Prefix=s3.prefix
    )
    for page in pages:
        for item in page.get("Contents", []):
            key = item["Key"]
            relative = key.removeprefix(s3.prefix).lstrip("/")
            if not relative or key.endswith("/"):
                continue
            if any(part.startswith(".") for part in relative.split("/")):
                continue
            path = (target / relative).resolve()
            if not path.is_relative_to(target):
                logger.warning(f"Skipping object outside the prefix: {key}")
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            client.download_file(s3.bucket, key, str(path))
            count += 1
    return count


def load_documents(config: IngestionConfig) -> list[Document]:
    match config.ingest.source_type:
        case SourceType.FILESYSTEM:
            logger.info(f"Loading documents from filesystem: {config.ingest.fs_path}")
            return read_directory(config.ingest.fs_path)

        case SourceType.S3:
            s3 = config.ingest.s3
            logger.info(f"Loading documents from s3://{s3.bucket}/{s3.prefix}")
            with tempfile.TemporaryDirectory() as directory:
                count = download_s3(s3, Path(directory))
                if count == 0:
                    raise ValueError(f"No files found in s3://{s3.bucket}/{s3.prefix}")
                logger.info(f"Downloaded {count} files")
                return read_directory(directory)

        case _:
            raise ValueError(
                f"Unknown ingest.source_type: {config.ingest.source_type!r}"
            )


def get_embed_dim(config: IngestionConfig, embed_model: BaseEmbedding) -> int:
    if config.embedding.dimensions:
        return config.embedding.dimensions
    dim = len(embed_model.get_text_embedding("dimension probe"))
    logger.info(f"Detected embedding dimension: {dim}")
    return dim


def get_pgvector_store(config: IngestionConfig, embed_model: BaseEmbedding):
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


def reset_pgvector_table(config: IngestionConfig) -> None:
    import sqlalchemy

    store = config.vector_store
    pg = store.pgvector
    url = sqlalchemy.URL.create(
        "postgresql+psycopg2",
        username=pg.user,
        password=pg.password.get_secret_value(),
        host=pg.host,
        port=pg.port,
        database=pg.database,
    )
    table = f'"{pg.schema_name}"."data_{store.collection}"'
    engine = sqlalchemy.create_engine(url)
    try:
        with engine.begin() as connection:
            connection.execute(sqlalchemy.text(f"DROP TABLE IF EXISTS {table}"))
    finally:
        engine.dispose()
    logger.info(f"Table {table} reset")


def create_vector_store(
    config: IngestionConfig, embed_model: BaseEmbedding
) -> BasePydanticVectorStore:
    store = config.vector_store

    match store.provider:
        case VectorStoreProvider.QDRANT:
            import qdrant_client
            from llama_index.vector_stores.qdrant import QdrantVectorStore

            client = qdrant_client.QdrantClient(url=store.qdrant.url)

            if client.collection_exists(store.collection):
                logger.info(f"Collection '{store.collection}' exists, deleting...")
                client.delete_collection(store.collection)
                logger.info(f"Collection '{store.collection}' deleted")

            return QdrantVectorStore(
                client=client,
                collection_name=store.collection,
            )

        case VectorStoreProvider.PGVECTOR:
            reset_pgvector_table(config)
            return get_pgvector_store(config, embed_model)

        case _:
            raise ValueError(f"Unknown vector_store.provider: {store.provider!r}")


def run_ingestion_pipeline(config: IngestionConfig) -> int:
    logger.info("Loading documents...")
    docs = load_documents(config)
    logger.info(f"Loaded {len(docs)} documents")

    embed_model = get_embed_model(config)

    logger.info("Splitting and embedding documents...")

    pipeline = IngestionPipeline(
        transformations=[
            SentenceSplitter(
                chunk_size=config.ingest.chunk_size,
                chunk_overlap=config.ingest.chunk_overlap,
            ),
            embed_model,
        ],
    )

    nodes = pipeline.run(documents=docs)

    # Replace the old index only now: if embedding fails, it stays usable.
    logger.info("Writing to vector store...")
    create_vector_store(config, embed_model).add(nodes)
    logger.info(f"Ingested {len(docs)} documents -> {len(nodes)} chunks")

    return len(nodes)


def main() -> None:
    try:
        log_config_file()
        config = IngestionConfig()
        logger.info(
            f"Starting ingestion with {config.vector_store.provider.value} "
            f"collection: {config.vector_store.collection}"
        )
        logger.info(
            f"Embedding provider: {config.embedding.provider.value}, "
            f"model: {config.embedding.model}"
        )

        num_chunks = run_ingestion_pipeline(config)
        logger.info(f"Ingestion complete: {num_chunks} chunks")

    except Exception as e:
        logger.error(f"Ingestion failed: {e}")
        raise


if __name__ == "__main__":
    main()
