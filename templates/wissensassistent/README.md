# Wissensassistent

Sources of the images `wissensassistent-ingest` and `wissensassistent-retrieval`
(built in `.github/workflows/build-images.yaml`). The chart lives in
`apps/skip-api/charts/wissensassistent`. The rest of this file covers running it without the platform.

A small RAG setup as a uv workspace with two packages:

| Package | What it does |
|---|---|
| `ingest/` | Loads the documents in `data/`, splits and embeds them, and stores them in Qdrant. |
| `retrieval/` | Answers questions over the stored documents with an LLM, served as an OpenAI-compatible API. |

## Run with Docker

```sh
cp .env.example .env   # then set MISTRAL_API_KEY
docker compose up --build
```

This starts Qdrant, runs the ingestion once (the collection is deleted and
rebuilt on every `up`), then starts the retrieval API on
http://localhost:8000 and Open WebUI on http://localhost:3000.

Open http://localhost:3000 (login is disabled via `WEBUI_AUTH=false`) and
chat with the model `Wissensassistent`.

The API can also be called directly:

```sh
curl http://localhost:8000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model": "Wissensassistent", "messages": [{"role": "user", "content": "Wann hat die Bibliothek geöffnet?"}]}'
```

Endpoints: `GET /health`, `GET /v1/models`, `POST /v1/chat/completions`
(supports `"stream": true`).

## Configuration

Settings live in `config.yaml` in the repo root, shared by both packages.
API keys do not belong there; they stay in `.env`.

| Key | Default | Used by |
|---|---|---|
| `embedding.provider` | `litellm` (or `mistral`, `ollama`) | both |
| `embedding.model` | required for litellm; `mistral-embed` (mistral), `nomic-embed-text` (ollama) | both |
| `embedding.api_base` | none (ollama: `http://localhost:11434`) | both |
| `llm.provider` | `litellm` (or `mistral`, `ollama`) | retrieval |
| `llm.model` | required for litellm; `mistral-small-latest` (mistral), `llama3.2` (ollama) | retrieval |
| `llm.api_base` | none (ollama: `http://localhost:11434`) | retrieval |
| `llm.context_window` | `32000`; only for models the library does not know | retrieval |
| `vector_store.provider` | `qdrant` (or `pgvector`) | both |
| `vector_store.collection` | `docs` | both |
| `vector_store.qdrant.url` | required for qdrant | both |
| `ingest.source_type` | `filesystem` (or `s3`) | ingest |
| `ingest.s3.*` | `endpoint_url`, `region`, `bucket`, `prefix`, `access_key`, `secret_key` | ingest |
| `ingest.fs_path` | `/data` | ingest |
| `ingest.chunk_size` / `ingest.chunk_overlap` | `512` / `50` | ingest |
| `retrieval.top_k` | `5` | retrieval |
| `retrieval.model_id` | `rag-agent` | retrieval |
| `retrieval.system_prompt` | empty; placed before system messages of the client | retrieval |

Environment variables (and `.env`) take precedence over the file. A nested
key is addressed with a double underscore, e.g. `VECTOR_STORE__QDRANT__URL` or
`RETRIEVAL__TOP_K`. Docker Compose uses this to set the Qdrant URL and the
data path inside the containers.

API keys: `MISTRAL_API_KEY` is used for both embeddings and the LLM unless
`EMBEDDING__API_KEY` or `LLM__API_KEY` is set.

The file is read from `config.yaml` in the working directory; set
`CONFIG_FILE` to use another path. In Docker it is mounted into the
containers, so a change only needs `docker compose up` again, not a rebuild.

For Ollama running on the host, set the API base to
`http://host.docker.internal:11434`.

## Run locally

Run from the repo root so `config.yaml` and `.env` are found:

```sh
uv sync --all-packages
docker compose up -d qdrant

uv run --package ingest python ingest/ingest.py
uv run --package retrieval uvicorn server:app --app-dir retrieval
```

## Deploy with Helm

The chart in `helm/wissensassistent` deploys Qdrant, the ingestion job, the
retrieval API and Open WebUI.

The cluster must be able to pull the two application images. Build and push
them, or import them into a local cluster:

```sh
docker compose build ingest retrieval
k3d image import wissensassistent-ingest wissensassistent-retrieval -c <cluster>
```

```sh
helm upgrade --install rag helm/wissensassistent \
  --namespace rag --create-namespace \
  --set secrets.mistralApiKey=$MISTRAL_API_KEY
```

The ingestion runs as a job after every install and upgrade and rebuilds the
collection.

| Value | Default | Purpose |
|---|---|---|
| `config.*` | same keys as `config.yaml` | Rendered into the `config.yaml` used by ingest and retrieval. `vector_store.qdrant.url` and `ingest.fs_path` are set by the chart. |
| `secrets.mistralApiKey`, `secrets.embeddingApiKey`, `secrets.llmApiKey` | empty | API keys, stored in a Secret. |
| `secrets.existingSecret` | empty | Use an existing Secret instead (keys `MISTRAL_API_KEY`, `EMBEDDING__API_KEY`, `LLM__API_KEY`). |
| `gateway.existingSecret` | empty | Secret with `endpoint` and `api-key` of a LiteLLM gateway, for embeddings and LLM. |
| `qdrant.enabled` | `true` | Deploy Qdrant; set to `false` and give `qdrant.externalUrl` to use an existing one. |
| `qdrant.persistence.*` | enabled, `5Gi` | Storage for Qdrant. |
| `ingest.enabled` | `true` | Run the ingestion job. |
| `ingest.image.*`, `retrieval.image.*` | `ghcr.io/fhswf/pg-skip-platform/wissensassistent-{ingest,retrieval}:latest` | Application images. |
| `ingest.s3.existingSecret` | empty | Secret with the S3 access, for `config.ingest.source_type: s3`. |
| `ingest.existingClaim` | empty | PVC with the documents, mounted at `ingest.dataPath`. Without it the documents baked into the ingest image are used. |
| `retrieval.replicaCount`, `retrieval.service.*` | `1`, `ClusterIP:8000` | Retrieval API. |
| `openWebui.enabled` | `true` | Deploy Open WebUI. |
| `openWebui.auth` | `false` | Enable the Open WebUI login. |
| `openWebui.oidc.*` | empty | OpenID Connect login (`existingSecret`, `publicUrl`); replaces the login form. |
| `openWebui.ingress.*` | disabled | Ingress for Open WebUI (`className`, `host`, `annotations`, `tls`). |
| `*.resources`, `*.nodeSelector`, `*.tolerations`, `*.affinity`, `*.extraEnv` | limits set, rest empty | Per component. |

Any other setting can be overridden per component through `extraEnv`, e.g.
`RETRIEVAL__TOP_K`.
