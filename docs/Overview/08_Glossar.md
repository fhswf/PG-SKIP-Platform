# PG-SKIP-Platform: Glossar - Technische Begriffe

Dieses Glossar erklärt technische Begriffe und Konzepte, die in der PG-SKIP-Platform Dokumentation verwendet werden.

---

## A

### ApplicationSpec

**Definition:** Zentrale Datenstruktur, die eine bereitgestellte Anwendung vollständig beschreibt.

**Zusammensetzung:**
- `components`: Liste von Komponenten (z.B. JupyterNotebook, APIService)
- `capabilities`: Liste von benötigten Plattform-Services (z.B. LLM-Provider, S3-Speicher)

**Beispiel:**
```python
spec = ApplicationSpec(
    components=[
        JupyterNotebook(name="notebook", port=8888),
    ],
    capabilities=[
        CapabilityRequest(type="llm-provider", config={"model": "gpt-4"})
    ]
)
```

**Siehe auch:** [SDK & Templates](05_SDK_Templates.md)

---

### API Endpoint

**Definition:** Eine URL-Ressource im REST-API, die Anfragen empfängt und Antworten sendet.

**Beispiele in PG-SKIP-Platform:**
- `GET /healthz` – Health Check
- `GET /api/templates` – Template-Liste
- `GET /api/templates/{id}` – Template-Details

**Siehe auch:** [Backend API](03_Backend_API.md)

---

## B

### Bootstrap (bootstrap.py)

**Definition:** Startroutine, die beim API-Start die Template-Service-Instanz erzeugt und Templates lädt.

**Aufgabe:**
```python
def get_template_service() -> TemplateService:
    # 1. Pfad zu plugins/templates ermitteln
    # 2. DirectoryTemplateProvider erzeugen
    # 3. InMemoryTemplateRepository erzeugen
    # 4. TemplateService zusammenbauen
    # 5. Templates laden
    return service
```

**Siehe auch:** [Backend API](03_Backend_API.md)

---

### Build-Prozess (Template)

**Definition:** Der Prozess, in dem eine Template-Konfiguration in eine `ApplicationSpec` umgewandelt wird.

**Ablauf:**
1. Benutzer stellt Configuration bereit
2. Template.build(config) wird aufgerufen
3. ApplicationSpec wird erzeugt
4. (Zukünftig: Kubernetes-Manifeste werden generiert)

**Siehe auch:** [SDK & Templates](05_SDK_Templates.md)

---

## C

### Capability (Fähigkeit)

**Definition:** Ein von der Plattform bereitgestellter Service, den Templates anfordern können.

**Typen:**
- `llm-provider` – LLM-Zugriff (GPT-4, Claude, etc.)
- `s3-storage` – Cloud-Speicher
- `monitoring` – Observability & Alerting
- `database` – Persistente Datenspeicherung

**Beispiel:**
```python
CapabilityRequest(
    type="llm-provider",
    config={"model": "gpt-4", "temperature": 0.7}
)
```

**Siehe auch:** [SDK & Templates](05_SDK_Templates.md)

---

### Component (Komponente)

**Definition:** Eine dedizierte Bereitstellungseinheit innerhalb einer Anwendung.

**Typen:**
- `JupyterNotebook` – Jupyter-Umgebung
- `APIService` – REST-API Service
- `Database` – Persistente Datenspeicherung
- `CustomComponent` – Beliebige Kubernetes-Workload

**Beispiel:**
```python
notebook = JupyterNotebook(
    name="data-science-notebook",
    port=8888,
    packages=["numpy", "pandas"],
    cpu="4",
    memory="8Gi"
)
```

**Siehe auch:** [SDK & Templates](05_SDK_Templates.md)

---

### Container Registry

**Definition:** Ein Service, der Container-Images speichert und verwaltet.

**Zweck in PG-SKIP-Platform:**
- Lokale k3d-Registry für Development: `localhost:5001`
- Speicherung von API- und Web-Images

**Siehe auch:** [Deployment Guide](06_Deployment.md)

---

## D

### Dependency Injection (DI)

**Definition:** Design-Pattern, bei dem Abhängigkeiten von außen in eine Komponente injiziert werden.

**FastAPI-Beispiel:**
```python
@app.get("/api/templates")
def list_templates(service: TemplateService = Depends(get_template_service)):
    # service wird von FastAPI injiziert
    return service.list_templates()
```

**Vorteil:** Testbarkeit, Loose Coupling

**Siehe auch:** [Backend API](03_Backend_API.md)

---

### DirectoryTemplateProvider

**Definition:** Komponente, die Templates aus einem lokalen Verzeichnis (plugins/templates) entdeckt.

**Funktionsweise:**
1. Durchsucht plugins/templates rekursiv
2. Sucht nach Python-Packages mit `__init__.py`
3. Importiert Packages dynamisch
4. Registriert alle Template-Subklassen

**Layouts (unterstützt):**
- **Flat**: `plugin_dir/__init__.py`
- **Src**: `plugin_dir/src/package/__init__.py`

**Siehe auch:** [Backend API](03_Backend_API.md)

---

## E

### Entry Point (Python)

**Definition:** Mechanismus zur Registrierung von Packages in der Python-Distribution.

**In PG-SKIP-Platform:**
- Alternativer Mechanismus zu DirectoryTemplateProvider
- Ermöglicht über pip installierte Template-Packages
- Verwendet `importlib.metadata.entry_points`

**Beispiel (pyproject.toml):**
```toml
[project.entry-points."skip.templates"]
my-template = "my_template:MyTemplate"
```

**Siehe auch:** [Backend API](03_Backend_API.md)

---

## H

### Health Check

**Definition:** Ein einfacher Endpoint, der prüft, ob der Service läuft.

**In PG-SKIP-Platform:**
- Endpoint: `GET /healthz`
- Antwort: `{"status": "ok"}`

**Siehe auch:** [Backend API](03_Backend_API.md)

---

## I

### In-Memory Repository

**Definition:** Speicherung von Daten im Arbeitsspeicher (RAM) statt in einer Datenbank.

**Aktuell:**
```python
class InMemoryTemplateRepository:
    def add(template): ...
    def list(): ...
    def get(id): ...
```

**Begrenzung:** Verliert Daten beim Neustart  
**Zukünftig:** Persistierung in PostgreSQL/MongoDB

**Siehe auch:** [Backend API](03_Backend_API.md)

---

## K

### Kubernetes (K8s)

**Definition:** Open-Source Container-Orchestrierungsplattform.

**In PG-SKIP-Platform:**
- Production-Deployment-Ziel
- Lokale Development mit k3d
- Manifest-Verwaltung mit Kustomize
- Automation mit Skaffold

**Siehe auch:** [Deployment Guide](06_Deployment.md)

---

### k3d

**Definition:** Leichte Kubernetes-Distribution für lokale Entwicklung.

**In PG-SKIP-Platform:**
- Erstellt lokale K8s-Cluster schnell
- Mit integriertem Container Registry
- Setup über `scripts/run-local.sh`

**Verwendung:**
```bash
scripts/run-local.sh --recreate --dev
```

**Siehe auch:** [Deployment Guide](06_Deployment.md)

---

## L

### Layered Architecture (Schichtenarchitektur)

**Definition:** Architektur-Pattern, bei dem die Anwendung in logische Schichten unterteilt ist.

**In PG-SKIP-Platform:**
1. **Presentation Layer** – SvelteKit Frontend
2. **API Layer** – FastAPI + Business Logic
3. **Core Layer** – Template Discovery & Registry
4. **Plugin Layer** – Template Implementations
5. **SDK Layer** – Abstraktion für Plugin-Entwicklung

**Vorteil:** Klare Verantwortlichkeiten, Testbarkeit, Wartbarkeit

**Siehe auch:** [Architektur](01_Architektur.md)

---

## M

### Mermaid Diagram

**Definition:** Textbasierte Diagramme (flowcharts, sequence diagrams, etc.).

**Verwendung in dieser Dokumentation:**
- Architektur-Übersichten
- Datenflüsse
- Komponentenbeziehungen
- Deployment-Diagramme

**Syntax:** ` ```mermaid ... ``` `

---

### MkDocs

**Definition:** Static Site Generator für Dokumentation.

**In PG-SKIP-Platform:**
- Konfiguration in `mkdocs.yml`
- Dokumentation in `docs/`
- Material Theme für moderne UI

**Siehe auch:** [Entwicklung](07_Entwicklung.md)

---

## P

### Pydantic

**Definition:** Python-Library für Data Validation und Settings Management.

**In PG-SKIP-Platform:**
- Validierung von Template-Konfigurationen
- Definieren von Config-Schemas
- Type-Hints und Runtime-Validierung

**Beispiel:**
```python
class DataScienceConfig(BaseModel):
    notebook_name: str
    packages: list[str] = ["numpy"]
```

**Siehe auch:** [Backend API](03_Backend_API.md), [SDK & Templates](05_SDK_Templates.md)

---

### Plugin (Template-Plugin)

**Definition:** Ein Python-Package, das ein oder mehrere Templates implementiert.

**Struktur:**
```
plugins/templates/mein-template/
├── src/mein_template/
│   ├── __init__.py       # Template-Klasse hier
│   └── py.typed
├── pyproject.toml        # uv Workspace-Paket
└── README.md
```

**Konvention:**
- Erbt von `skip_sdk.Template`
- Implementiert `build(config) -> ApplicationSpec`

**Siehe auch:** [SDK & Templates](05_SDK_Templates.md)

---

### Provider Pattern

**Definition:** Design-Pattern, bei dem eine Komponente Daten/Services bereitstellt.

**In PG-SKIP-Platform:**
```python
class TemplateProvider(Protocol):
    def discover() -> Iterable[TemplateDefinition]: ...
```

**Implementierungen:**
- `DirectoryTemplateProvider` – Aus lokalen Verzeichnissen
- `EntryPointTemplateProvider` – Aus installed Packages
- `StaticTemplateProvider` – Statische Testlisten

**Siehe auch:** [Backend API](03_Backend_API.md)

---

## R

### Repository Pattern

**Definition:** Design-Pattern zur Abstraktion von Datenspeicherung.

**In PG-SKIP-Platform:**
```python
class TemplateRepository(Protocol):
    def add(template): ...
    def list() -> list: ...
    def get(id) -> Template: ...
```

**Vorteil:** Kann später zu echter Datenbank wechseln

**Siehe auch:** [Backend API](03_Backend_API.md)

---

### REST API

**Definition:** Representational State Transfer – Architektur für web-basierte APIs.

**In PG-SKIP-Platform:**
- HTTP-basiert (GET, POST, etc.)
- JSON für Request/Response
- FastAPI als Framework

**Siehe auch:** [Backend API](03_Backend_API.md)

---

## S

### Service Layer

**Definition:** Schicht, die Business-Logic und Orchestrierung enthält.

**In PG-SKIP-Platform:**
```python
class TemplateService:
    def __init__(provider, repository):
        self.provider = provider
        self.repository = repository
    
    def load_templates(): ...
    def build(template_id, config): ...
```

**Verantwortlichkeiten:**
- Provider orchestrieren
- Repository verwalten
- Business-Rules implementieren

**Siehe auch:** [Backend API](03_Backend_API.md)

---

### Skaffold

**Definition:** Tool für Development und Deployment-Automation in Kubernetes.

**In PG-SKIP-Platform:**
- Konfiguration: `skaffold.yaml`
- `skaffold dev` – Watch & Hot-Reload
- `skaffold deploy` – Production Deploy

**Verwendung:**
```bash
scripts/run-local.sh --dev
# Startet Skaffold mit auto-reload
```

**Siehe auch:** [Deployment Guide](06_Deployment.md)

---

### SvelteKit

**Definition:** Modernes Web-Framework basierend auf Svelte.

**In PG-SKIP-Platform:**
- Frontend-Framework
- TypeScript-Support
- Routing & SSR/SSG
- Component-basierte Architektur

**Siehe auch:** [Frontend Web](04_Frontend_Web.md)

---

## T

### Template (SKIP Template)

**Definition:** Ein wiederverwendbares Konfigurations-Blueprint für Anwendungen.

**Struktur:**
```python
class MeineVorlage(Template):
    @classmethod
    def name() -> str: "Meine Vorlage"
    
    @classmethod
    def version() -> str: "1.0.0"
    
    @classmethod
    def description() -> str: "Beschreibung..."
    
    @classmethod
    def config_model() -> type[BaseModel]:
        return MeineConfig  # Pydantic-Modell
    
    def build(config: MeineConfig) -> ApplicationSpec:
        # Erstelle ApplicationSpec aus Config
        return spec
```

**Lifecycle:**
1. **Discovery** – Provider entdeckt Template
2. **Loading** – Repository speichert Template
3. **Configuration** – Benutzer konfiguriert Template
4. **Validation** – Pydantic validiert Config
5. **Build** – ApplicationSpec wird erzeugt

**Siehe auch:** [SDK & Templates](05_SDK_Templates.md)

---

### Template Definition

**Definition:** Metadaten-Container für ein Template.

```python
@dataclass(frozen=True)
class TemplateDefinition:
    id: str                           # Eindeutige ID
    template_cls: type[Template]      # Template-Klasse
    
    @property
    def name() -> str: ...
    @property
    def version() -> str: ...
    @property
    def description() -> str: ...
    @property
    def config_model() -> BaseModel: ...
```

**Siehe auch:** [Backend API](03_Backend_API.md)

---

### Template Registry

**Definition:** Speicher und Verwaltung von Templates.

**In PG-SKIP-Platform:**
- Provider entdeckt Templates
- Repository speichert sie
- Service orchestriert beides

**Siehe auch:** [Backend API](03_Backend_API.md)

---

### Type Hints / Type Annotations

**Definition:** Explizite Typ-Deklarationen im Code (Python 3.5+).

**In PG-SKIP-Platform:**
```python
def list_templates(self) -> list[TemplateDefinition]:
    return self.repository.list()
```

**Vorteile:**
- IDE Autocompletion
- Static Type Checking (mit Pylance/mypy)
- Dokumentation
- Bug Prevention

**Siehe auch:** [Backend API](03_Backend_API.md)

---

## U

### uv (Python Package Manager)

**Definition:** Ultraschnelle Python Package Manager (Rust-basiert).

**In PG-SKIP-Platform:**
- Workspace-Management für multiple Packages
- Dependency-Auflösung
- Virtual Environment Handling
- Lock-File: `uv.lock`

**Verwendung:**
```bash
uv sync                              # Alle Abhängigkeiten installieren
uv run --package skip-api uvicorn    # API starten
uv add package-name                  # Package hinzufügen
```

**Siehe auch:** [Entwicklung](07_Entwicklung.md)

---

## V

### Validation (Pydantic)

**Definition:** Runtime-Überprüfung von Datentypen und Business-Rules.

**In PG-SKIP-Platform:**
```python
config = template.config_model.model_validate(raw_config)
# → Wirft ValidationError wenn ungültig
```

**Validiert:**
- Datentypen
- Erforderliche Felder
- Custom Constraints
- Nested Objects

**Siehe auch:** [Backend API](03_Backend_API.md), [SDK & Templates](05_SDK_Templates.md)

---

## W

### Workspace (uv)

**Definition:** Ein Projekt mit mehreren lokalen Packages, verwaltet von uv.

**In PG-SKIP-Platform (pyproject.toml):**
```toml
[tool.uv.workspace]
members = [
    "apps/skip-api",
    "packages/skip-sdk",
    "plugins/templates/*",
]
```

**Vorteile:**
- Shared Dependencies
- Lokale Package-Abhängigkeiten
- Einfaches Co-Development

**Siehe auch:** [Entwicklung](07_Entwicklung.md)

---

## Y

### YAML (YAML Ain't Markup Language)

**Definition:** Menschenlesbares Datenformat für Konfiguration.

**In PG-SKIP-Platform:**
- Docker Compose: `docker-compose.yaml`
- Kubernetes Manifeste
- Skaffold: `skaffold.yaml`
- Kustomize: `kustomization.yaml`

**Beispiel:**
```yaml
services:
  skip-api:
    container_name: skip-api
    ports:
      - '8000:8000'
```

**Siehe auch:** [Deployment Guide](06_Deployment.md)

---

## Z

### Zero-Downtime Deployment

**Definition:** Deployment neuer Code ohne Service-Unterbrechung.

**In PG-SKIP-Platform (geplant):**
- Rolling Updates in Kubernetes
- Blue-Green Deployment
- Canary Releases mit Skaffold

**Siehe auch:** [Deployment Guide](06_Deployment.md)

---

## Schnellreferenz nach Rolle

### Backend-Entwickler
- [Service Layer](#s) | [Provider Pattern](#p) | [Pydantic](#p) | [Dependency Injection](#d)

### Frontend-Entwickler
- [SvelteKit](#s) | [REST API](#r) | [Type Hints](#t)

### Template-Entwickler
- [Template](#t) | [ApplicationSpec](#a) | [Component](#c) | [Capability](#c)

### DevOps/Infrastructure
- [Kubernetes](#k) | [k3d](#k) | [Skaffold](#s) | [Docker](#d)

### Alle
- [Layered Architecture](#l) | [uv](#u) | [Workspace](#w)

---

**Siehe auch:**
- [Architektur Übersicht](01_Architektur.md)
- [Backend API](03_Backend_API.md)
- [SDK & Templates](05_SDK_Templates.md)

**Letzte Aktualisierung:** 2026-06-15
