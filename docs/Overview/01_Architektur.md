# PG-SKIP-Platform: System-Architektur

## Überblick

Die PG-SKIP-Platform ist eine modulare, layered-Architektur, die drei Hauptebenen umfasst:

1. **Presentation Layer** (Web-UI)
2. **API Layer** (REST Backend + Business Logic)
3. **Plugin & Storage Layer** (Templates, Discovery, Persistierung)

Diese Seite dokumentiert die technische Architektur, Komponentenbeziehungen und Datenflüsse.

## System-Architektur-Diagramm

```mermaid
graph TB
    subgraph Client["🖥️ Presentation Layer"]
        Browser["Web Browser"]
        UI["SvelteKit UI<br/>(TypeScript/Svelte)"]
    end
    
    subgraph API["⚙️ API Layer"]
        Router["FastAPI Router<br/>(main.py)"]
        HTTPLayer["HTTP Endpoints<br/>/healthz, /api/templates"]
        Service["TemplateService<br/>(Business Logic)"]
        Validation["Pydantic<br/>Validation"]
    end
    
    subgraph Core["🔌 Core Logic"]
        Provider["TemplateProvider<br/>(Discovery)"]
        DirectoryProvider["DirectoryTemplateProvider<br/>(Plugin Loading)"]
        EntryPointProvider["EntryPointTemplateProvider<br/>(Package Entry Points)"]
    end
    
    subgraph Storage["💾 Storage & Persistence"]
        Repository["TemplateRepository<br/>(In-Memory)"]
        Registry["Template<br/>Registry"]
    end
    
    subgraph Plugins["🎁 Plugin System"]
        PluginDir["plugins/templates/"]
        Template1["jupyter-template"]
        Template2["example-template"]
        CustomTemplates["... Custom Templates"]
    end
    
    subgraph SDK["📚 SDK & Development"]
        PySDK["skip_sdk<br/>(Python Package)"]
        TemplateBase["Template Base Class"]
        AppSpec["ApplicationSpec"]
        Components["Components<br/>(Jupyter, API, etc.)"]
    end
    
    Browser -->|HTTP Requests| UI
    UI -->|REST API Calls| Router
    Router -->|HTTP Response| UI
    Router -->|orchestrates| Service
    Service -->|discovers| Provider
    Provider -->|branches to| DirectoryProvider
    Provider -->|or branches to| EntryPointProvider
    DirectoryProvider -->|loads from| PluginDir
    PluginDir -->|contains| Template1
    PluginDir -->|contains| Template2
    PluginDir -->|contains| CustomTemplates
    DirectoryProvider -->|sends to| Repository
    EntryPointProvider -->|sends to| Repository
    Service -->|validates with| Validation
    Service -->|manages| Repository
    Template1 -->|extends| TemplateBase
    Template2 -->|extends| TemplateBase
    CustomTemplates -->|extend| TemplateBase
    TemplateBase -->|part of| PySDK
    TemplateBase -->|creates| AppSpec
    AppSpec -->|uses| Components
    
    style Browser fill:#f0f9ff
    style UI fill:#0ea5e9
    style Router fill:#3b82f6
    style Service fill:#6366f1
    style Provider fill:#8b5cf6
    style Repository fill:#a855f7
    style PySDK fill:#d946ef
    style AppSpec fill:#ec4899
    style PluginDir fill:#f43f5e
```

## Schichtenmodell (Layered Architecture)

### 1. Präsentationsschicht (Presentation Layer)

**Komponenten:** SvelteKit Frontend (Svelte + TypeScript)

**Verantwortlichkeiten:**
- Benutzeroberfläche für Template-Verwaltung
- Deployment-Management-UI
- API-Integration (REST Calls)
- State Management (lokale und globale States)
- Responsive Design

**Technologie:**
- **SvelteKit**: Moderne Svelte-Framework mit SSR/SSG
- **TypeScript**: Type-Safe Frontend-Entwicklung
- **Tailwind CSS**: Utility-first CSS
- **Vite**: Fast Build Tool
- **Components**: Wiederverwendbare UI-Komponenten

**Zuständigkeit:**
- Nur Darstellung und User-Interaktion
- Delegiert Geschäftslogik an Backend API

---

### 2. API-Schicht (API Layer)

**Komponenten:** FastAPI Backend + Business Logic

#### HTTP Router & Endpoints (main.py)

```python
# Haupteinstiegspunkt der API
GET /healthz              # Health Check
GET /api/templates        # Template-Liste
GET /api/templates/{id}   # Template-Details
# (zukünftig: POST /api/deploy, GET /api/deployments, etc.)
```

**Verantwortlichkeiten:**
- HTTP-Request-Verarbeitung
- Request/Response-Serialisierung
- Dependency Injection (z.B. TemplateService)

---

#### Template Service Layer (service.py)

Die `TemplateService` ist die zentrale **Business-Logic-Komponente**:

```python
class TemplateService:
    def load_templates()           # Lädt alle Templates
    def list_templates()           # Listet verfügbare Templates auf
    def get_template(id)           # Holt ein spezifisches Template
    def get_config_model(id)       # Gibt das Konfigurationsmodell
    def validate_config(id, config) # Validiert Konfiguration
    def build(id, config)          # Baut ApplicationSpec aus Config
```

**Verantwortlichkeiten:**
- Orchestrierung von Provider und Repository
- Template-Verwaltung (Laden, Auflisten, Abrufen)
- Validierung von Konfigurationen (via Pydantic)
- Erstellen von ApplicationSpecs aus Templates

---

### 3. Plugin & Storage Schicht (Core Logic Layer)

#### Template Provider (provider.py)

**Zwei Implementierungen:**

**DirectoryTemplateProvider** (Primär):
- Entdeckt Templates aus einem lokalen Verzeichnis (`/plugins/templates`)
- Unterstützt zwei Layouts:
  - **Flat Layout**: `plugin_dir/__init__.py`
  - **Src Layout**: `plugin_dir/src/package/__init__.py`
- Dynamischer Import von Packages
- Hot-Reload während der Entwicklung (Cache-Leerung)

**EntryPointTemplateProvider** (Fallback):
- Entdeckt Templates über Python Entry Points
- Nützlich für verteilte, installierte Packages
- Verwendet `importlib.metadata.entry_points`

**Verantwortlichkeiten:**
- Template-Erkennung aus verschiedenen Quellen
- Dynamischer Python-Import
- Error Handling für ungültige Templates

---

#### Template Repository (repository.py)

**Implementierung:** `InMemoryTemplateRepository`

```python
class InMemoryTemplateRepository:
    def add(template)        # Template hinzufügen
    def list()              # Alle Templates auflisten
    def get(id)             # Template abrufen
```

**Verantwortlichkeiten:**
- In-Memory-Speicherung von geladenen Templates
- Einfache Key-Value-Lookups
- (Zukünftig: Persistierung in Datenbank möglich)

---

#### Template Definition (definition.py)

```python
@dataclass(frozen=True)
class TemplateDefinition:
    id: str                                    # Eindeutige ID
    template_cls: type[Template[Any]]          # Template-Klasse
    
    @property
    def name() -> str                 # Template-Name
    @property
    def version() -> str              # Template-Version (Semantic Versioning)
    @property
    def description() -> str          # Kurzbeschreibung
    @property
    def config_model() -> BaseModel    # Pydantic-Config-Schema
```

---

### 4. Plugin System (Plugins Layer)

**Verzeichnisstruktur:**

```
plugins/templates/
├── jupyter-template/
│   ├── src/
│   │   └── jupyter_template/
│   │       ├── __init__.py          # Template-Klasse hier definiert
│   │       ├── py.typed             # PEP 561: Type hints marker
│   │       └── ...
│   ├── pyproject.toml              # uv Workspace-Paket
│   └── README.md
│
├── example-template/
│   └── src/...
│
└── custom-templates/
    └── ...
```

**Konvention:**
- Jeder Ordner ist ein **unabhängiges Python-Package**
- Muss mindestens eine **Template-Subklasse** enthalten (erbt von `skip_sdk.Template`)
- Wird vom `DirectoryTemplateProvider` automatisch erkannt

---

### 5. SDK Layer (skip_sdk)

**Zweck:** Vereinfachte Template-Entwicklung für Plugin-Entwickler

#### Template Base Class

```python
class Template(Generic[T]):
    @classmethod
    def name() -> str                  # Template-Name
    @classmethod
    def version() -> str               # Semantic Version
    @classmethod
    def description() -> str           # Kurzbeschreibung
    @classmethod
    def config_model() -> type[BaseModel]  # Pydantic-Config
    
    def build(config: T) -> ApplicationSpec  # Hauptmethode
```

#### ApplicationSpec

Zentrale Datenstruktur, die eine bereitgestellte Anwendung beschreibt:

```python
@dataclass
class ApplicationSpec:
    components: list[Component]              # Dedizierte Einheiten (z.B. Pod)
    capabilities: list[CapabilityRequest]    # Benötigte Dienste
```

#### Components

Vordefinierte Komponententypen:

- **JupyterNotebook**: Jupyter-Umgebung mit konfigurierbaren Packages
- **APIService**: REST-API Service (FastAPI, Flask, etc.)
- **Database**: Persistente Datenspeicherung
- **CustomComponent**: Beliebige Kubernetes-Workload

#### Capabilities

Von der Plattform bereitgestellte Dienste:

- **llm-provider**: LLM-Access (GPT-4, Claude, etc.)
- **s3-storage**: Cloud-Speicher
- **monitoring**: Observability & Alerting
- **custom**: Beliebige externe Services

---

## Datenfluss: Template-Lifecycle

```mermaid
sequenceDiagram
    participant Browser as 🖥️ Browser
    participant API as 🔧 FastAPI API
    participant Service as 📋 TemplateService
    participant Provider as 🔍 Provider
    participant Repo as 💾 Repository
    participant Plugins as 🎁 Plugins
    participant SDK as 📚 SDK

    Browser->>API: GET /api/templates
    API->>Service: list_templates()
    
    Note over Service: First time?<br/>Load templates
    Service->>Provider: discover()
    Provider->>Plugins: Import from /plugins/templates
    Plugins->>SDK: Inherit from Template class
    SDK-->>Plugins: ✓ Class loaded
    Plugins-->>Provider: ✓ Templates found
    Provider->>Repo: add(TemplateDefinition)
    Repo-->>Provider: ✓ Stored
    
    Provider-->>Service: Iterable[TemplateDefinition]
    Service-->>API: list[TemplateDefinition]
    API-->>Browser: JSON response

    rect rgb(200, 150, 255)
    Note over Browser,SDK: Later: User configures & builds
    Browser->>API: POST /api/templates/{id}/build<br/>{config_data}
    API->>Service: build(id, config_data)
    Service->>Repo: get(id)
    Repo-->>Service: TemplateDefinition
    Service->>Service: validate_config(config_data)
    Service->>SDK: template.build(validated_config)
    SDK-->>Service: ApplicationSpec
    Service-->>API: ApplicationSpec
    API-->>Browser: JSON response
    end
```

---

## Deployment-Architektur

### Lokal: Docker Compose

```
┌─────────────────────────────────────────────┐
│          Docker Compose Network             │
├──────────────────────┬──────────────────────┤
│                      │                      │
│  skip-api (8000)     │  skip-web (5173)     │
│  ┌────────────────┐  │  ┌────────────────┐  │
│  │ FastAPI Server │  │  │ SvelteKit Dev  │  │
│  │ Uvicorn        │  │  │ Vite Server    │  │
│  │                │  │  │                │  │
│  │ + Templates    │  │  │ + UI           │  │
│  └────────────────┘  │  └────────────────┘  │
│         ▲            │         ▲            │
│         └──── REST API ────────┘            │
│                      │                      │
│              Volumes:                       │
│         .:/app (code sync)                  │
│         plugins/templates (shared)          │
│                                             │
└─────────────────────────────────────────────┘
```

### Production: Kubernetes mit k3d

```
┌─────────────────────────────────────────────────────────────┐
│                  k3d Kubernetes uster                       │
├────────────────────┬────────────────────────────────────────┤
│                    │                                        │
│  skip-api Pod      │  skip-web Pod                          │
│  ┌──────────────┐  │  ┌──────────────────────────────────┐  │ 
│  │  FastAPI     │  │  │  SvelteKit Production Build      │  │
│  │  Container   │  │  │  Node.js Container               │  │
│  │  Port 8000   │  │  │  Port 5173                       │  │
│  └──────────────┘  │  └──────────────────────────────────┘  │ 
│         ▲          │              ▲                         │
│         └──────────┼──────────────┘                         │
│            ClusterIP Service                                │
│                    │                                        │
│   Ingress Controller                                        │
│   (localhost:8000 routing)                                  │
│                    │                                        │
└────────────────────┼────────────────────────────────────────┘
                     │
                     ▼
        🌐 Browser (localhost:8000)
```

### Container Registry (k3d)

```
┌─────────────────────────────────────┐
│  k3d Container Registry             │
│  (localhost:5001)                   │
├─────────────────────────────────────┤
│                                     │
│  skip-api:latest                    │
│  skip-web:latest                    │
│  (+ other images)                   │
│                                     │
└─────────────────────────────────────┘
```

---

## Komponentenabhängigkeiten

```mermaid
graph LR
    WebUI["skip-web<br/>(Frontend)"]
    API["skip-api<br/>(Backend)"]
    SDK["skip-sdk<br/>(SDK)"]
    Templates["Template<br/>Plugins"]
    
    WebUI -->|REST API| API
    API -->|imports & uses| SDK
    Templates -->|extends| SDK
    API -->|discovers & loads| Templates
    
    style WebUI fill:#0ea5e9
    style API fill:#3b82f6
    style SDK fill:#8b5cf6
    style Templates fill:#f43f5e
```

---

## Technology Stack Detailbeschreibung

| Komponente | Technologie | Version | Zweck |
|-----------|------------|---------|-------|
| **Backend** | FastAPI | ≥0.136.1 | Modernes, schnelles Web-Framework |
| | Uvicorn | ≥0.47.0 | ASGI Application Server |
| | Pydantic | ≥2.13.4 | Data Validation & Serialization |
| | PyYAML | ≥6.0.3 | Template-Konfiguration |
| **Frontend** | SvelteKit | Latest | Reactive Web Framework |
| | Svelte | Latest | Component Framework |
| | TypeScript | Latest | Type-Safe JavaScript |
| | Tailwind CSS | Latest | Utility-First CSS |
| **SDK** | Python | ≥3.13 | Programming Language |
| | Pydantic | ≥2.13.4 | Config Schema Definition |
| **Package Mgmt** | uv | Latest | Python Package Manager (Workspace) |
| **Runtime** | Python 3.13 | Latest | Backend Runtime |
| | Node.js 22.18 | Latest | Frontend Runtime |
| **Containers** | Docker | Latest | Container Runtime |
| | Docker Compose | Latest | Local Orchestration |
| **Kubernetes** | k3d | Latest | Lightweight K8s (Local Dev) |
| | Skaffold | Latest | Dev & Deploy Automation |
| **Build Tools** | Vite | Latest | Frontend Bundler |
| **Documentation** | MkDocs | Latest | Static Site Generator |

---

## Skalierungs-Überlegungen

### Horizontal Skalierung (Future)

Für Multi-Pod Deployments:

1. **API Pods** können horizontal skaliert werden (stateless)
2. **Template Repository** würde zentrale Datenbank benötigen
3. **Web Pods** können beliebig repliziert werden
4. **Load Balancer** würde Traffic verteilen

### Persistierung (Future)

Für Produktions-Deployments:

```
In-Memory (current)  →  PostgreSQL / MongoDB (planned)
  ↓
Deployment-History, Audit-Logs, Template-Versioning
```

---

## Security-Überlegungen

| Aspekt | Aktuell | Zukünftig |
|--------|---------|----------|
| **Authentifizierung** | Keine | JWT/OAuth2 |
| **Autorisierung** | Keine | RBAC (Role-Based Access Control) |
| **API Security** | Keine | Rate Limiting, API Keys |
| **Data Encryption** | Keine | TLS/SSL, Secrets Management |
| **Audit Logging** | Keine | Full Audit Trail |

---

## Erweiterungspunkte (Extension Points)

Die Architektur unterstützt Erweiterungen an mehreren Stellen:

### 1. Neue Template-Typen hinzufügen
```python
# plugins/templates/mein-template/src/mein_template/__init__.py
class MeineVorlage(Template):
    # Template-Implementierung
    pass
```

### 2. Neue Components hinzufügen
```python
# skip-sdk/src/skip_sdk/components.py
@dataclass
class MeineComponent(Component):
    # Custom Component-Felder
    pass
```

### 3. Neue Capabilities hinzufügen
```python
# skip-sdk/src/skip_sdk/application_spec.py
class CapabilityRequest:
    type: "meine-capability"
    config: {...}
```

### 4. Neue API-Endpoints hinzufügen
```python
# apps/skip-api/main.py
@app.post("/api/new-endpoint")
def my_endpoint():
    # Neue Funktionalität
    pass
```

---

**Siehe auch:**
- [Backend API Details](03_Backend_API.md)
- [SDK & Templates](05_SDK_Templates.md)
- [Deployment Guide](06_Deployment.md)

**Letzte Aktualisierung:** 2026-06-15
