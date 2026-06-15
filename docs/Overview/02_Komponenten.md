# PG-SKIP-Platform: Komponenten-Übersicht

Diese Seite bietet einen detaillierten Überblick über alle Komponenten der PG-SKIP-Platform: ihre Aufgaben, Verantwortlichkeiten und wie sie zusammenarbeiten.

---

## Komponenten-Übersicht Diagramm

```mermaid
graph TB
    subgraph Presentation["🖥️ Presentation Layer"]
        A["Web UI<br/>(SvelteKit)"]
    end
    
    subgraph API_Layer["⚙️ API Layer"]
        B["FastAPI<br/>Main Router"]
        C["HTTP Endpoints"]
        D["Service Layer<br/>(TemplateService)"]
    end
    
    subgraph Core_Layer["🔌 Core Logic Layer"]
        E["Provider Interface"]
        F["DirectoryTemplateProvider"]
        G["EntryPointTemplateProvider"]
        H["InMemoryRepository"]
    end
    
    subgraph Plugin_Layer["🎁 Plugin Layer"]
        I["Plugin Directory<br/>plugins/templates/"]
        J["jupyter-template"]
        K["example-template"]
        L["Custom Templates"]
    end
    
    subgraph SDK_Layer["📚 SDK Layer"]
        M["skip_sdk Package"]
        N["Template Base Class"]
        O["ApplicationSpec"]
        P["Components"]
        Q["Capabilities"]
    end
    
    A -->|REST API| B
    B -->|routes to| C
    C -->|delegates| D
    D -->|uses| E
    E -->|implements| F
    E -->|or implements| G
    F -->|discovers| I
    I -->|contains| J
    I -->|contains| K
    I -->|contains| L
    F -->|stores in| H
    G -->|stores in| H
    D -->|queries| H
    J -->|extends| N
    K -->|extends| N
    L -->|extend| N
    N -->|part of| M
    N -->|creates| O
    O -->|uses| P
    O -->|uses| Q
    
    style A fill:#0ea5e9
    style B fill:#3b82f6
    style D fill:#6366f1
    style E fill:#8b5cf6
    style M fill:#d946ef
    style I fill:#f43f5e
```

---

## 1. Skip-API (Backend)

### Zweck
Die Skip-API ist das Backend der Plattform. Sie:
- Empfängt HTTP-Requests von der Web-UI
- Lädt und verwaltet Templates
- Validiert Konfigurationen
- Erstellt ApplicationSpecs
- Stellt REST-Endpunkte bereit

### Struktur

```
apps/skip-api/
├── main.py                    # 📌 HTTP-Router und Endpoints
├── bootstrap.py               # 🚀 Service Initialization
├── templates/
│   ├── provider.py           # 🔍 Template Discovery
│   ├── repository.py         # 💾 Template Storage
│   ├── service.py            # 📋 Business Logic
│   ├── definition.py         # 📝 Metadata Container
│   ├── errors.py             # ⚠️ Error Classes
│   └── registry.py           # 📖 Template Registry
├── Dockerfile                # 🐳 Container Image
└── pyproject.toml           # 📦 Dependencies
```

### Komponenten im Detail

#### main.py – HTTP-Router

**Aufgaben:**
- FastAPI-App initialisieren
- HTTP-Routen definieren
- Request/Response-Handling
- Dependency Injection

**Beispiel-Endpunkte:**
```python
@app.get("/healthz")
def healthz() -> dict:
    return {"status": "ok"}

@app.get("/api/templates")
def list_templates(service: TemplateService = Depends(get_template_service)):
    return [
        TemplateResponse(
            id=t.id, 
            name=t.name, 
            version=t.version, 
            description=t.description
        )
        for t in service.list_templates()
    ]
```

**Verantwortlichkeiten:**
- URL-Routing
- Content-Negotiation (JSON)
- Error Responses
- Dependency Injection Setup

---

#### bootstrap.py – Initialization

**Aufgabe:** Zusammenbau der TemplateService beim App-Start.

```python
def get_template_service() -> TemplateService:
    # 1. Path zu plugins/templates finden
    templates_dir = Path(__file__).resolve().parents[2] / "plugins" / "templates"
    
    # 2. Service-Komponenten erzeugen
    service = TemplateService(
        repository=InMemoryTemplateRepository(),
        provider=DirectoryTemplateProvider(templates_dir),
    )
    
    # 3. Templates laden
    service.load_templates()
    
    return service
```

**Verantwortlichkeiten:**
- Path-Auflösung
- Service-Orchestrierung
- Initial Template Loading
- Dependency Configuration

---

#### templates/provider.py – Discovery

**Aufgabe:** Templates aus verschiedenen Quellen entdecken.

```python
class TemplateProvider(Protocol):
    def discover() -> Iterable[TemplateDefinition]: ...

class DirectoryTemplateProvider:
    # Entdeckt Templates aus plugins/templates/
    # Unterstützt: Flat Layout, Src Layout
    # Dynamischer Import + Hot-Reload

class EntryPointTemplateProvider:
    # Entdeckt über Python Entry Points
    # Nützlich für verteilte Packages
```

**Verantwortlichkeiten:**
- Verzeichnis-Durchsuchung (oder Entry Point Lookup)
- Python-Import-Verwaltung
- Template-Validierung
- Error Handling

---

#### templates/repository.py – Storage

**Aufgabe:** In-Memory Speicherung von Templates.

```python
class InMemoryTemplateRepository:
    def __init__(self):
        self._templates: dict[str, TemplateDefinition] = {}
    
    def add(self, template: TemplateDefinition): ...
    def list(self) -> list[TemplateDefinition]: ...
    def get(self, template_id: str) -> TemplateDefinition: ...
```

**Verantwortlichkeiten:**
- Key-Value Storage
- Lookup-Optimierung
- Error Handling (NotFound)

---

#### templates/service.py – Business Logic

**Aufgabe:** Orchestrierung von Provider und Repository.

```python
class TemplateService:
    def load_templates(self) -> None:
        # Provider.discover() aufrufen
        # Alle Templates in Repository laden
        
    def list_templates(self) -> list[TemplateDefinition]:
        # Alle Templates auflisten
        
    def get_template(self, template_id: str) -> TemplateDefinition:
        # Spezifisches Template abrufen
        
    def build(self, template_id: str, raw_config: dict) -> ApplicationSpec:
        # 1. Template holen
        # 2. Config validieren
        # 3. template.build() aufrufen
        # 4. ApplicationSpec zurückgeben
```

**Verantwortlichkeiten:**
- Service-Orchestrierung
- Validierung (Pydantic)
- Template Building
- Error Handling

---

### API-Abhängigkeiten

```
fastapi ≥0.136.1       → Webframework
pydantic ≥2.13.4       → Data Validation
uvicorn ≥0.47.0        → ASGI Server
pyyaml ≥6.0.3          → Template-Konfiguration
skip-sdk               → Template SDK (Workspace)
```

---

## 2. Skip-Web (Frontend)

### Zweck
Die Skip-Web ist die Benutzeroberfläche. Sie:
- Zeigt verfügbare Templates an
- Ermöglicht Template-Konfiguration
- Zeigt Deployment-Status
- Bietet intuitive Navigation
- Kommuniziert mit Backend-API

### Struktur

```
apps/skip-web/
├── src/
│   ├── app.d.ts               # TypeScript Declarations
│   ├── app.html               # HTML Entry Point
│   ├── routes/                # 🛣️ SvelteKit Routes
│   │   ├── +layout.svelte     # Root Layout
│   │   ├── +page.svelte       # Home Page
│   │   ├── deployments/       # Deployments Section
│   │   │   ├── +page.svelte
│   │   │   └── +page.server.ts
│   │   └── templates/         # Templates Section
│   │       ├── +page.svelte
│   │       └── template-card.svelte
│   ├── lib/                   # 📚 Shared Libraries
│   │   ├── index.ts           # Exports
│   │   ├── utils.ts           # Helper Functions
│   │   ├── components/        # 🧩 UI Components
│   │   │   ├── app-sidebar.svelte
│   │   │   ├── nav.svelte
│   │   │   ├── search-form.svelte
│   │   │   └── ui/            # Base UI Components
│   │   ├── hooks/             # 🪝 Custom Hooks
│   │   └── assets/            # 🎨 Static Assets
│   └── vitest-examples/       # ✅ Test Examples
├── Dockerfile                 # 🐳 Container Image
├── svelte.config.js          # Svelte Config
├── vite.config.ts            # Vite Config
├── playwright.config.ts      # E2E Test Config
├── tsconfig.json             # TypeScript Config
├── package.json              # Dependencies
└── README.md
```

### Wichtige Komponenten

#### Routes

**+layout.svelte** – Root Layout
- App-Wrapper
- Navigation
- Globale CSS

**+page.svelte** (Home)
- Landing Page
- Quick Start Informationen

**deployments/** – Deployment Verwaltung
- Listet aktive Deployments
- Zeigt Status & Logs

**templates/** – Template Verwaltung
- Listet verfügbare Templates
- Template-Konfiguration
- Deploy-Formular

---

#### UI Components

**app-sidebar.svelte**
- Navigation-Sidebar
- Project Logo
- Navigation Links

**search-form.svelte**
- Template-Suche
- Filter/Sorting

**nav.svelte**
- Haupt-Navigation

**ui/** – Base Components
- Avatar, Badge
- Button, Input
- Dialog, Dropdown
- etc.

---

### Frontend-Abhängigkeiten

```json
{
  "dependencies": {
    "svelte": "latest",
    "@sveltejs/kit": "latest",
    "vite": "latest",
    "tailwindcss": "latest",
    "typescript": "latest"
  },
  "devDependencies": {
    "playwright": "latest",
    "vitest": "latest",
    "@testing-library/svelte": "latest"
  }
}
```

---

## 3. Skip-SDK (Template Development Kit)

### Zweck
Das Skip-SDK abstrahiert die Komplexität der Kubernetes-Template-Entwicklung. Es ermöglicht:
- Einfache Template-Erstellung
- Type-Safe Configuration
- Wiederverwendbare Komponenten
- Plattform-Services (Capabilities)

### Struktur

```
packages/skip-sdk/
├── src/skip_sdk/
│   ├── __init__.py           # 📌 Exports
│   ├── template.py           # 📝 Base Template Class
│   ├── application_spec.py   # 📋 ApplicationSpec Definition
│   ├── components.py         # 🧩 Component Types
│   └── capabilities.py       # 🎯 Capability Types
├── tests/
│   ├── test_template.py      # ✅ Template Tests
│   └── test_application_spec.py
├── pyproject.toml            # 📦 Metadata
└── README.md
```

### Zentrale Klassen

#### Template Base Class

```python
class Template(Generic[T]):
    @classmethod
    def name() -> str:
        """Template-Name"""
    
    @classmethod
    def version() -> str:
        """Semantic Version"""
    
    @classmethod
    def description() -> str:
        """Kurzbeschreibung"""
    
    @classmethod
    def config_model() -> type[BaseModel]:
        """Pydantic Config Schema"""
    
    def build(config: T) -> ApplicationSpec:
        """Erstelle ApplicationSpec aus Configuration"""
```

#### ApplicationSpec

```python
@dataclass
class ApplicationSpec:
    components: list[Component]              # Deployment Units
    capabilities: list[CapabilityRequest]    # Services
```

#### Components

```python
@dataclass
class JupyterNotebook(Component):
    name: str
    port: int = 8888
    packages: list[str] = []
    cpu: str = "1"
    memory: str = "1Gi"

@dataclass
class APIService(Component):
    name: str
    port: int = 8000
    image: str = ""
    replicas: int = 1

@dataclass
class Database(Component):
    name: str
    type: str  # "postgresql", "mongodb", etc.
    port: int
```

---

## 4. Template Plugins

### Zweck
Template-Plugins sind konkrete Implementierungen, die von der Plattform geladen werden.

### Struktur

```
plugins/templates/
├── jupyter-template/
│   ├── src/jupyter_template/
│   │   ├── __init__.py       # 📌 Template Klasse
│   │   └── py.typed
│   ├── pyproject.toml        # 📦 Workspace-Paket
│   └── README.md
│
└── example-template/
    ├── src/example_template/
    │   └── __init__.py
    ├── pyproject.toml
    └── README.md
```

### Beispiel-Template

```python
# plugins/templates/jupyter-template/src/jupyter_template/__init__.py

from pydantic import BaseModel
from skip_sdk import Template, ApplicationSpec
from skip_sdk.components import JupyterNotebook

class JupyterConfig(BaseModel):
    notebook_name: str = "jupyter-notebook"
    packages: list[str] = ["numpy", "pandas"]
    cpu: str = "2"
    memory: str = "4Gi"

class JupyterTemplate(Template):
    @classmethod
    def name(cls) -> str:
        return "Jupyter Template"
    
    @classmethod
    def version(cls) -> str:
        return "0.1.0"
    
    @classmethod
    def description(cls) -> str:
        return "Deploy Jupyter notebooks"
    
    @classmethod
    def config_model(cls) -> type[BaseModel]:
        return JupyterConfig
    
    def build(self, config: JupyterConfig) -> ApplicationSpec:
        notebook = JupyterNotebook(
            name=config.notebook_name,
            packages=config.packages,
            cpu=config.cpu,
            memory=config.memory
        )
        return ApplicationSpec(components=[notebook])
```

---

## 5. Container Orchestration (Docker & Kubernetes)

### Docker Images

```dockerfile
# apps/skip-api/Dockerfile
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/
WORKDIR /app
COPY . .
RUN uv sync --frozen --package skip-api
CMD ["uv", "run", "--frozen", "--package", "skip-api", "uvicorn", ...]

# apps/skip-web/Dockerfile
FROM node:22.18-slim
WORKDIR /app
COPY ./package*.json .
RUN npm i
COPY . .
EXPOSE 5173
CMD ["npm", "run", "dev"]
```

### Docker Compose (Local Development)

```yaml
services:
  skip-api:
    build:
      context: .
      dockerfile: ./apps/skip-api/Dockerfile
    ports: ['8000:8000']
    volumes: ['.:/app']
    command: 'uv run ... uvicorn ... --reload'

  skip-web:
    build:
      context: ./apps/skip-web
    ports: ['5173:5173']
    volumes: ['./apps/skip-web:/app']
    environment:
      API_URL: http://skip-api:8000
    depends_on: [skip-api]
```

### Kubernetes (Production)

```yaml
# k8s/base/deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: skip-api
spec:
  replicas: 1
  template:
    spec:
      containers:
      - name: skip-api
        image: skip-api:latest
        ports:
        - containerPort: 8000

# k8s/overlays/local/kustomization.yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
patchesStrategicMergePatches:
- - # Overrides für lokale Entwicklung
```

---

## Komponenten-Interaktions-Diagramm

```mermaid
sequenceDiagram
    participant Browser as 🖥️ Browser
    participant Web as 📱 SvelteKit
    participant API as 🔧 FastAPI
    participant Service as 📋 Service
    participant Provider as 🔍 Provider
    participant Plugins as 🎁 Plugins

    Browser->>Web: Öffne http://localhost:5173
    Web->>API: GET /api/templates
    API->>Service: list_templates()
    alt Erste Anfrage
        Service->>Provider: discover()
        Provider->>Plugins: Laden aus plugins/templates/
        Plugins-->>Provider: TemplateDefinitions
        Provider->>Service: ✓ Gefunden
    end
    Service->>API: [Template1, Template2, ...]
    API->>Web: JSON Response
    Web->>Browser: Zeige Template-Liste

    Browser->>Web: Wähle Template & Konfiguriere
    Web->>API: POST /api/templates/{id}/build<br/>{config}
    API->>Service: build(id, config)
    Service->>Service: validate_config()
    Service->>Plugins: template.build(config)
    Plugins-->>Service: ApplicationSpec
    Service->>API: ✓ ApplicationSpec
    API->>Web: JSON Response
    Web->>Browser: Zeige Deploy-Bestätigung
```

---

## Abhängigkeitsbaum

```
skip-platform/
├── skip-api (FastAPI Backend)
│   ├── fastapi
│   ├── pydantic
│   ├── skip-sdk ← (lokal)
│   └── pyyaml
│
├── skip-web (SvelteKit Frontend)
│   ├── svelte
│   ├── typescript
│   └── tailwindcss
│
├── skip-sdk (Python SDK)
│   └── pydantic
│
└── template-plugins
    ├── jupyter-template
    │   └── skip-sdk ← (lokal)
    └── example-template
        └── skip-sdk ← (lokal)
```

---

## Schnellreferenz: Wer macht Was?

| Komponente | Aufgabe | Sprache |
|-----------|--------|---------|
| **skip-api** | HTTP-API, Template-Management | Python |
| **skip-web** | Benutzeroberfläche | TypeScript/Svelte |
| **skip-sdk** | Template-Entwicklung-Toolkit | Python |
| **jupyter-template** | Jupyter-Notebook-Vorlage | Python |
| **Docker Compose** | Lokale Entwicklung | YAML |
| **Kubernetes** | Production Deployment | YAML |

---

**Siehe auch:**
- [Backend API Details](03_Backend_API.md)
- [Frontend Web Details](04_Frontend_Web.md)
- [SDK & Templates](05_SDK_Templates.md)
- [Deployment Guide](06_Deployment.md)

**Letzte Aktualisierung:** 2026-06-15
