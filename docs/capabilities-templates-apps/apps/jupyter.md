# Jupyter Notebook

- **Template-Pfad**: `templates/jupyter/`
- **Template-Name**: `jupyter-notebook`
- **Version**: `1.0.0`
- **Kategorien**: `development`, `data-science`, `ai`

---

## Beschreibung

Verwaltete Jupyter-Notebook-Umgebung für Data Science, Python-Entwicklung und Datenanalyse mit persistentem Arbeitsverzeichnis unter `/home/jovyan/work`.

---

## Parameter

| Parameter | Typ | Standard | Beschreibung |
| :--- | :--- | :--- | :--- |
| `variant` | `enum` | `minimal` | Basis-Image (`minimal`, `scipy`, `datascience` aus `quay.io/jupyter/*-notebook`) |
| `size` | `enum` | `small` | Ressourcenprofil (`small`: 1 CPU / 2 GiB, `medium`: 2 CPU / 4 GiB, `large`: 4 CPU / 8 GiB) |
| `storageSize` | `string` | `5Gi` | Größe des persistenten Speichers (`/home/jovyan/work`) |
| `accessToken` | `string` *(erweitert)* | `skip` | Token für die Jupyter-Anmeldung (`JUPYTER_TOKEN`; leer = ohne Anmeldung) |
| `llmAccess` | `boolean` | `false` | Optionaler Zugang zum LiteLLM-Gateway |

---

## Komponenten & Capabilities

- **Komponente**: `jupyter` (HTTP-Port 8888, via Ingress exponiert)
- **Capability (optional)**: `llm` (`llm-access`), aktiviert bei `llmAccess: true`, setzt `OPENAI_BASE_URL` und `OPENAI_API_KEY`.
