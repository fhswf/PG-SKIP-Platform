# PG-SKIP-Platform: Backend API - Detaillierte Dokumentation

Diese Seite dokumentiert die Skip-API Backend-Komponente im Detail: Architektur, Funktionsweise, HTTP-Endpunkte und Template-Discovery-Mechanismus.

---

## Backend-Architektur Übersicht

```mermaid
graph TB
    subgraph HTTP["HTTP Layer"]
        Router["FastAPI<br/>Router<br/>(main.py)"]
        Endpoints["HTTP Endpoints<br/>/healthz<br/>/api/templates"]
    end
    
    subgraph BusinessLogic["Business Logic Layer"]
        Service["TemplateService<br/>(service.py)"]
        Validation["Pydantic<br/>Validation"]
    end
    
    subgraph Discovery["Discovery & Loading"]
        Provider["TemplateProvider<br/>(provider.py)"]
        DirProvider["DirectoryTemplateProvider"]
        EntryProvider["EntryPointTemplateProvider"]
    end
    
    subgraph Storage["Storage Layer"]
        Repository["TemplateRepository<br/>(repository.py)"]
        InMemRepo["InMemoryTemplateRepository"]
    end
    
    subgraph Bootstrap["Bootstrap"]
        BootService["get_template_service()<br/>(bootstrap.py)"]
    end
    
    Router -->|routes| Endpoints
    Endpoints -->|delegates| Service
    Service -->|orchestrates| Provider
    Service -->|validates| Validation
    Service -->|queries| Repository
    Provider -->|implements| DirProvider
    Provider -->|or| EntryProvider
    DirProvider -->|stores in| Repository
    EntryProvider -->|stores in| Repository
    Repository -->|contains| InMemRepo
    BootService -->|creates| Service
    Router -->|depends on| BootService
    
    style Router fill:#3b82f6
    style Service fill:#6366f1
    style Provider fill:#8b5cf6
    style Repository fill:#a855f7
    style BootService fill:#d946ef
```

---

## 1. HTTP-Router (main.py)

### Übersicht

`main.py` ist der **Einstiegspunkt** der FastAPI-Anwendung. Sie:
- Definiert HTTP-Routen
- Handelt Request/Response
- Injiziert Dependencies (Dependency Injection Pattern)
- Serialisiert Responses zu JSON

### Dateistruktur

```python
# apps/skip-api/main.py

from bootstrap import get_template_service
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel
from templates.service import TemplateService

# ═══════════════════════════════════════════════════════
# 1. Response Model
# ═══════════════════════════════════════════════════════

class TemplateResponse(BaseModel):
    id: str
    name: str
    version: str
    description: str

# ═══════════════════════════════════════════════════════
# 2. FastAPI App
# ═══════════════════════════════════════════════════════

app = FastAPI(
    title="SKIP API",
    version="0.1.0",
    description="Deploy Helm-based app templates to Kubernetes.",
)

# ═══════════════════════════════════════════════════════
# 3. Routes
# ═══════════════════════════════════════════════════════

@app.get("/healthz", tags=["Status"])
def healthz() -> dict[str, str]:
    """Health Check - prüfe ob API läuft."""
    return {"status": "ok"}

@app.get("/api/templates", response_model=list[TemplateResponse], tags=["Templates"])
def list_templates(service: TemplateService = Depends(get_template_service)):
    """Liste alle verfügbaren Templates auf."""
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

### HTTP Endpunkte

#### GET /healthz

**Zweck:** Prüft ob die API läuft (Health Check).

**Request:**
```bash
curl http://localhost:8000/healthz
```

**Response (200 OK):**
```json
{
    "status": "ok"
}
```

**Verantwortung:** Lädt keine Templates, nur Status-Check.

---

#### GET /api/templates

**Zweck:** Listet alle verfügbaren Templates mit Metadaten auf.

**Request:**
```bash
curl http://localhost:8000/api/templates
```

**Response (200 OK):**
```json
[
    {
        "id": "jupyter-template",
        "name": "Jupyter Notebook Template",
        "version": "0.1.0",
        "description": "Deploy Jupyter notebooks on Kubernetes"
    },
    {
        "id": "example-template",
        "name": "Example Template",
        "version": "0.1.0",
        "description": "A simple example template"
    }
]
```

**Aufruf-Ablauf:**
1. Request kommt an `/api/templates`
2. FastAPI injiziert `TemplateService` über `Depends(get_template_service)`
3. `service.list_templates()` wird aufgerufen
4. Response wird zu JSON serialisiert
5. HTTP 200 OK wird gesendet

---

#### Zukünftige Endpunkte (Planned)

```python
@app.get("/api/templates/{template_id}")
def get_template(template_id: str, service = Depends(...)):
    """Get template details including config schema"""

@app.post("/api/templates/{template_id}/validate")
def validate_config(template_id: str, config: dict, service = Depends(...)):
    """Validate a template configuration"""

@app.post("/api/templates/{template_id}/build")
def build(template_id: str, config: dict, service = Depends(...)):
    """Build ApplicationSpec from config"""

@app.get("/api/deployments")
def list_deployments(service = Depends(...)):
    """List all deployments"""

@app.post("/api/deploy")
def deploy(template_id: str, config: dict, service = Depends(...)):
    """Deploy a template"""
```

---

## 2. Bootstrap Service (bootstrap.py)

### Aufgabe

Die `bootstrap.py` Datei **initialisiert den TemplateService** beim API-Start und stellt ihn via Dependency Injection zur Verfügung.

### Quellcode

```python
# apps/skip-api/bootstrap.py

from pathlib import Path
from templates.provider import DirectoryTemplateProvider, EntryPointTemplateProvider
from templates.repository import InMemoryTemplateRepository
from templates.service import TemplateService

def get_template_service() -> TemplateService:
    """
    Erstellt und konfiguriert den TemplateService.
    
    Diese Funktion wird von FastAPI via Depends() aufgerufen
    und stellt den Service allen Endpoints zur Verfügung.
    """
    
    # 1. Path zu plugin-verzeichnis ermitteln
    templates_dir = Path(__file__).resolve().parents[2] / "plugins" / "templates"
    
    # 2. Service zusammenbauen
    service = TemplateService(
        repository=InMemoryTemplateRepository(),
        provider=DirectoryTemplateProvider(templates_dir),
    )
    
    # 3. Templates laden (erstes Mal)
    service.load_templates()
    
    return service
```

### Path-Auflösung Erklärung

```
/home/stefan/Schreibtisch/Git/PG-SKIP-Platform/
├── apps/skip-api/
│   └── bootstrap.py          ← __file__
│       └── .resolve()        → /home/.../bootstrap.py
│           └── .parents[0]   → /home/.../apps/skip-api/
│               └── .parents[1] → /home/.../apps/
│                   └── .parents[2] → /home/.../  ← (3. parents = Workspace Root)
│                       └── / "plugins" / "templates"
│                           → /home/.../plugins/templates/
```

### Dependency Injection in FastAPI

```python
# In main.py:
@app.get("/api/templates")
def list_templates(service: TemplateService = Depends(get_template_service)):
    #                                          ╰─ Dependency Injection
    # FastAPI ruft get_template_service() auf und gibt den result an die Function
    return service.list_templates()
```

**Ablauf:**
1. FastAPI sieht `Depends(get_template_service)` Parameter
2. FastAPI ruft `get_template_service()` auf
3. Result wird an `service` Parameter gebunden
4. Endpoint-Funktion wird mit befüllten Parametern aufgerufen

---

## 3. Template Service Layer (service.py)

### Zweck

Die `TemplateService` Klasse ist die **zentrale Business-Logic-Komponente**. Sie orchestriert:
- Template-Provider (für Discovery)
- Template-Repository (für Storage)
- Konfigurationsvalidierung
- ApplicationSpec-Erstellung

### Quellcode

```python
# apps/skip-api/templates/service.py

from typing import Any
from pydantic import BaseModel
from skip_sdk.application_spec import ApplicationSpec
from .definition import TemplateDefinition
from .provider import TemplateProvider
from .repository import TemplateRepository

class TemplateService:
    def __init__(
        self,
        provider: TemplateProvider,
        repository: TemplateRepository,
    ) -> None:
        self.provider = provider
        self.repository = repository

    def load_templates(self) -> None:
        """
        Entdecke alle Templates vom Provider
        und speichere sie im Repository.
        """
        for template in self.provider.discover():
            self.repository.add(template)

    def list_templates(self) -> list[TemplateDefinition]:
        """Gib alle geladenen Templates zurück."""
        return self.repository.list()

    def get_template(self, template_id: str) -> TemplateDefinition:
        """Hole ein spezifisches Template."""
        return self.repository.get(template_id)

    def get_config_model(self, template_id: str) -> type[BaseModel]:
        """Gib das Pydantic-Config-Schema eines Templates."""
        template = self.repository.get(template_id)
        return template.config_model

    def validate_config(
        self,
        template_id: str,
        raw_config: dict[str, Any],
    ) -> BaseModel:
        """
        Validiere eine Raw-Config gegen das Template-Schema.
        
        Wirft ValidationError wenn ungültig.
        """
        template = self.repository.get(template_id)
        return template.config_model.model_validate(raw_config)

    def build(
        self,
        template_id: str,
        raw_config: dict[str, Any],
    ) -> ApplicationSpec:
        """
        Erstelle ApplicationSpec aus Configuration.
        
        Ablauf:
        1. Template holen
        2. Config validieren
        3. template.build() aufrufen
        4. ApplicationSpec zurückgeben
        """
        template = self.repository.get(template_id)

        # Validiere Config
        config = template.config_model.model_validate(raw_config)

        # Erstelle Template-Instanz
        instance = template.template_cls()

        # Rufe build() auf
        return instance.build(config)
```

### Verwendungsbeispiel

```python
# Verwende Service in einem Endpoint
service = TemplateService(...)

# 1. Liste Templates
templates = service.list_templates()

# 2. Hole spezifisches Template
template = service.get_template("jupyter-template")

# 3. Validiere Config
config_model = service.get_config_model("jupyter-template")
config = config_model.model_validate({
    "notebook_name": "mein-notebook",
    "packages": ["numpy", "pandas"]
})

# 4. Oder: Build in einem Schritt
app_spec = service.build("jupyter-template", {
    "notebook_name": "mein-notebook",
    "packages": ["numpy", "pandas"]
})
```

---

## 4. Template Provider (provider.py)

### Zweck

Der Provider **entdeckt Templates** aus verschiedenen Quellen.

### Architektur

```mermaid
graph TB
    Provider["TemplateProvider<br/>(Protocol/Interface)"]
    
    DirProvider["DirectoryTemplateProvider<br/>(Primär)"]
    EntryProvider["EntryPointTemplateProvider<br/>(Fallback)"]
    StaticProvider["StaticTemplateProvider<br/>(Tests)"]
    
    Provider -->|implements| DirProvider
    Provider -->|implements| EntryProvider
    Provider -->|implements| StaticProvider
    
    DirProvider -->|discovers from| PluginDir["plugins/templates/"]
    EntryProvider -->|discovers from| PyEntryPoints["Python Entry Points"]
    StaticProvider -->|uses| StaticList["Static List"]
```

---

### DirectoryTemplateProvider

**Zweck:** Entdeckt Templates aus dem lokalen `plugins/templates` Verzeichnis.

```python
# apps/skip-api/templates/provider.py

class DirectoryTemplateProvider:
    """Entdeckt Templates aus einem Ordner statt aus installierten Entry Points."""

    def __init__(self, templates_dir: Path) -> None:
        self.templates_dir = Path(templates_dir)

    def discover(self) -> Iterable[TemplateDefinition]:
        """
        Durchsuche templates_dir und entdecke alle Template-Packages.
        
        Unterstützte Layouts:
        1. Flat Layout: plugin_dir/__init__.py
        2. Src Layout: plugin_dir/src/<package>/__init__.py
        """
        for plugin_dir in sorted(self.templates_dir.iterdir()):
            if not plugin_dir.is_dir():
                continue

            # Flat layout: plugin_dir itself is the package
            if (plugin_dir / "__init__.py").exists():
                if str(self.templates_dir) not in sys.path:
                    sys.path.insert(0, str(self.templates_dir))
                yield from self._load(plugin_dir)
                continue

            # Src layout: plugin_dir/src/<package>/
            src_dir = plugin_dir / "src"
            if src_dir.is_dir():
                for pkg_dir in sorted(src_dir.iterdir()):
                    if pkg_dir.is_dir() and (pkg_dir / "__init__.py").exists():
                        if str(src_dir) not in sys.path:
                            sys.path.insert(0, str(src_dir))
                        yield from self._load(pkg_dir)

    def _load(self, pkg_dir: Path) -> Iterable[TemplateDefinition]:
        """Lade ein Package und extrahiere Template-Klassen."""
        mod_name = pkg_dir.name

        # Hot-Reload: Modul aus Cache werfen für Development
        for cached in list(sys.modules):
            if cached == mod_name or cached.startswith(mod_name + "."):
                del sys.modules[cached]

        # Dynamischer Import
        module = importlib.import_module(mod_name)
        logger.info("Found template package: %s", mod_name)

        # Finde alle Template-Klassen
        found = [
            obj
            for _, obj in getmembers(module, isclass)
            if issubclass(obj, Template)
            and obj is not Template
            and obj.__module__.startswith(mod_name)  # Nur Klassen aus diesem Modul
        ]
        
        if not found:
            raise InvalidTemplatePluginError(
                f"Template plugin {mod_name!r} contains no Template subclass"
            )

        for cls in found:
            # Generiere stabile ID: Verzeichnisname, oder qualifiziert bei mehreren
            tid = mod_name if len(found) == 1 else f"{mod_name}.{cls.__name__}"
            yield TemplateDefinition(id=tid, template_cls=cls)
```

**Ablauf:**
1. Iteriere durch `plugins/templates/`
2. Für jedes Plugin-Verzeichnis
3. Prüfe Flat- oder Src-Layout
4. Importiere Python-Package dynamisch
5. Extrahiere Template-Subklassen
6. Generiere TemplateDefinition

**Beispiel:**

```
plugins/templates/
├── jupyter-template/
│   └── src/jupyter_template/
│       └── __init__.py        # Enthält: class JupyterTemplate(Template)
│
├── example-template/
│   ├── __init__.py            # Flat Layout
│   └── # Enthält: class ExampleTemplate(Template)
```

Discover-Ergebnis:
```python
[
    TemplateDefinition(id="jupyter-template", template_cls=JupyterTemplate),
    TemplateDefinition(id="example-template", template_cls=ExampleTemplate),
]
```

---

### EntryPointTemplateProvider

**Zweck:** Entdeckt Templates über Python Entry Points (für verteilte Packages).

```python
class EntryPointTemplateProvider:
    def __init__(self, group: str = TEMPLATES_ENTRY_POINT_GROUP) -> None:
        self.group = group

    def discover(self) -> Iterable[TemplateDefinition]:
        for entry_point in entry_points(group=self.group):
            print(f"Found templates: {entry_point}")
            obj = entry_point.load()

            if not isclass(obj):
                raise InvalidTemplatePluginError(
                    f"Template plugin {entry_point.name!r} must point to a class"
                )

            if not issubclass(obj, Template):
                raise InvalidTemplatePluginError(
                    f"Template plugin {entry_point.name!r} must subclass Template"
                )

            yield TemplateDefinition(
                id=entry_point.name,
                template_cls=obj,
            )
```

**Verwendung:** Wenn Templates als separate Packages installiert sind.

---

## 5. Template Repository (repository.py)

### Zweck

Das Repository speichert entdeckte Templates im Speicher (In-Memory).

```python
# apps/skip-api/templates/repository.py

class InMemoryTemplateRepository:
    def __init__(self):
        self._templates: dict[str, TemplateDefinition] = {}

    def add(self, template: TemplateDefinition) -> None:
        """Füge ein Template hinzu."""
        self._templates[template.id] = template

    def list(self) -> list[TemplateDefinition]:
        """Gib alle Templates zurück."""
        return list(self._templates.values())

    def get(self, template_id: str) -> TemplateDefinition:
        """Gib ein spezifisches Template zurück."""
        try:
            return self._templates[template_id]
        except KeyError:
            available = ", ".join(sorted(self._templates))
            raise KeyError(
                f"Unknown template {template_id!r}. Available: {available}"
            ) from None
```

**Eigenschaften:**
- Simple Key-Value Storage
- O(1) Lookup
- (Zukünftig: Kann durch Datenbank ersetzt werden)

---

## 6. Template Definition (definition.py)

### Zweck

Metadaten-Container für ein Template.

```python
# apps/skip-api/templates/definition.py

from dataclasses import dataclass
from typing import Any
from pydantic import BaseModel
from skip_sdk import Template

@dataclass(frozen=True)
class TemplateDefinition:
    id: str
    template_cls: type[Template[Any]]

    @property
    def name(self) -> str:
        return self.template_cls.name()

    @property
    def version(self) -> str:
        return self.template_cls.version()

    @property
    def description(self) -> str:
        return self.template_cls.description()

    @property
    def config_model(self) -> type[BaseModel]:
        return self.template_cls.config_model()
```

**Verwendung:**
```python
# Service hat TemplateDefinition
definition: TemplateDefinition = repo.get("jupyter-template")

# Zugiff auf Metadaten
print(definition.id)              # "jupyter-template"
print(definition.name)             # "Jupyter Template"
print(definition.version)          # "0.1.0"
print(definition.config_model)     # JupyterConfig (Pydantic Model)
```

---

## Datenfluss: Von Request zu Response

```mermaid
sequenceDiagram
    participant Client as 🖥️ Client
    participant API as ⚙️ FastAPI
    participant Bootstrap as 🚀 bootstrap.py
    participant Service as 📋 TemplateService
    participant Provider as 🔍 Provider
    participant Plugins as 🎁 Plugins
    participant Repo as 💾 Repository

    Client->>API: GET /api/templates
    
    alt Erste Anfrage
        API->>Bootstrap: Depends(get_template_service)
        Bootstrap->>Service: TemplateService(...)
        Service->>Provider: discover()
        Provider->>Plugins: Lade aus plugins/templates/
        Plugins->>Provider: TemplateDefinitions[]
        Provider->>Service: ✓
        Service->>Repo: add(template) für jedes
        Repo->>Service: ✓
    end
    
    API->>Service: list_templates()
    Service->>Repo: list()
    Repo->>Service: TemplateDefinition[]
    Service->>API: TemplateDefinition[]
    API->>API: Convert zu TemplateResponse
    API->>Client: JSON [200 OK]
```

---

## Fehlerbehandlung

### Mögliche Fehler

```python
# 1. Template nicht gefunden
KeyError: "Unknown template 'unknown-template'. Available: jupyter-template, example-template"

# 2. Ungültige Template-Klasse
InvalidTemplatePluginError: "Template plugin 'bad-template' must subclass Template"

# 3. Konfiguration ungültig
ValidationError: "field required" (Pydantic)

# 4. Plugin-Fehler beim Import
ImportError: "No module named 'my_template'"
```

### Fehlerbehandlung im Service

```python
def build(self, template_id: str, raw_config: dict[str, Any]) -> ApplicationSpec:
    try:
        template = self.repository.get(template_id)  # → KeyError
    except KeyError as e:
        logger.error(f"Template not found: {e}")
        raise

    try:
        config = template.config_model.model_validate(raw_config)  # → ValidationError
    except ValidationError as e:
        logger.error(f"Config validation failed: {e}")
        raise

    try:
        instance = template.template_cls()
        return instance.build(config)  # → Custom errors
    except Exception as e:
        logger.error(f"Template build failed: {e}")
        raise
```

---

## Dependencies

```toml
[project]
dependencies = [
    "skip-sdk",                    # Template SDK (lokal)
    "fastapi>=0.136.1",            # Web Framework
    "pydantic>=2.13.4",            # Data Validation
    "pyyaml>=6.0.3",               # YAML Parsing
    "uvicorn>=0.47.0",             # ASGI Server
]
```

---

## Logging

```python
import logging

logger = logging.getLogger(__name__)

logger.info("Found template package: %s", mod_name)
logger.error("Template plugin error: %s", error)
logger.debug("Discovering templates from %s", templates_dir)
```

**Logs können angesehen werden bei:**
```bash
docker compose logs -f skip-api
```

---

## Performance-Überlegungen

| Aspekt | Aktuell | Optimierung |
|--------|---------|------------|
| **Template Loading** | On-Startup | Lazy Loading (on-demand) |
| **Template Storage** | In-Memory | Persistente Datenbank |
| **Discovery** | Vollständig | Incremental (Datei-Watcher) |
| **Caching** | Keine | Template-Metadaten cachen |

---

**Siehe auch:**
- [Komponenten-Übersicht](02_Komponenten.md)
- [SDK & Templates](05_SDK_Templates.md)
- [Deployment Guide](06_Deployment.md)

**Letzte Aktualisierung:** 2026-06-15
