# App-Übersicht

Die SKIP Plattform stellt vorkonfigurierte Anwendungen als `AppTemplate`-Pakete bereit. Basis-Templates liegen im Plattform-Repository unter `templates/`, während fachliche Anwendungen und deren Container-Images im Repository [PG-SKIP-Applications](https://github.com/fhswf/PG-SKIP-Applications) entwickelt und über [Template-Quellen](../templates/sources.md) bzw. `ghcr.io/fhswf/pg-skip-applications/*` eingebunden werden. Die Dokumentation aller Anwendungen wird zentral hier gepflegt.

---

## Verfügbare Anwendungen

| Anwendung | Template-Name | Kategorien | Genutzte Capabilities | Details |
| :--- | :--- | :--- | :--- | :--- |
| **Jupyter Notebook** | `jupyter-notebook` | `development`, `data-science`, `ai` | Optional: `llm-access` | [Jupyter Notebook](jupyter.md) |
| **Marimo Notebook** | `marimo` | `development`, `data-science` | – | [Marimo Notebook](marimo.md) |
| **Open WebUI** | `open-webui` | `ai` | Pflicht: `llm-access` | [Open WebUI](openwebui.md) |
| **Angebotsprozess** | `angebotsprozess` | `sales` | Optional: `llm-access` | [Angebotsprozess](angebotsprozess.md) |
| **Serviceanfrage** | `serviceanfrage` | `service` | Optional: `llm-access` | [Serviceanfrage](serviceanfrage.md) |
| **Vision Quality Workbench** | `vision-quality-workbench` | `data-science`, `ai` | – | [Vision Quality Workbench](vision.md) |

---

## Verzeichnisaufbau im Repository

```text
templates/
├── angebotsprozess/
├── jupyter/
├── marimo/
├── openwebui/
├── serviceanfrage/
└── vision/
```

Nach Änderungen an Templates lässt sich der Katalog über `POST /api/templates/reload` neu einlesen und über `make test` automatisiert validieren.
