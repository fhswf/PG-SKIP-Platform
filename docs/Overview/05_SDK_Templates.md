# PG-SKIP-Platform: SDK & Templates - Entwicklerhandbuch

Diese Seite dokumentiert das Skip-SDK und wie man Templates erstellt. Sie richtet sich an Template-Entwickler.

---

## Skip-SDK Übersicht

Das Skip-SDK ist ein Python-Package, das die Komplexität der Kubernetes-Template-Entwicklung abstrahiert.

```mermaid
graph TB
    subgraph Abstraktion["SDK Abstraction Layer"]
        TemplateBase["Template<br/>(Base Class)"]
        AppSpec["ApplicationSpec<br/>(Blueprint)"]
    end
    
    subgraph Components["Component Models"]
        Jupyter["JupyterNotebook"]
        API["APIService"]
        DB["Database"]
        Custom["CustomComponent"]
    end
    
    subgraph Capabilities["Capability Models"]
        LLM["LLMProvider"]
        Storage["S3Storage"]
        Monitor["Monitoring"]
    end
    
    subgraph K8S["Kubernetes (Hidden)"]
        Pods["Pods"]
        Services["Services"]
        Manifests["Manifests"]
    end
    
    TemplateBase -->|creates| AppSpec
    AppSpec -->|uses| Components
    AppSpec -->|uses| Capabilities
    Components -->|compiles to| Pods
    Capabilities -->|compiles to| Services
    Pods -->|generates| Manifests
    Services -->|generates| Manifests
    
    style TemplateBase fill:#8b5cf6
    style AppSpec fill:#d946ef
    style Components fill:#ec4899
    style K8S fill:#6b7280
```

---

## 1. Projektstruktur (SDK)

```
packages/skip-sdk/
├── src/skip_sdk/
│   ├── __init__.py                 # Main exports
│   ├── template.py                 # Base Template class
│   ├── application_spec.py         # ApplicationSpec definition
│   ├── components.py               # Component types
│   ├── capabilities.py             # Capability types
│   └── py.typed                    # PEP 561: Type hints marker
├── tests/
│   ├── test_template.py
│   ├── test_application_spec.py
│   └── test_components.py
├── pyproject.toml
└── README.md
```

---

## 2. Template Base Class

### Definition

```python
# skip_sdk/src/skip_sdk/template.py

from abc import ABC, abstractmethod
from typing import Generic, TypeVar, Any
from pydantic import BaseModel

T = TypeVar('T', bound=BaseModel)

class Template(ABC, Generic[T]):
    """
    Base class for all SKIP templates.
    
    A template defines:
    - Metadata: name, version, description
    - Configuration schema (via config_model)
    - Build logic: how to create ApplicationSpec from config
    """
    
    @classmethod
    @abstractmethod
    def name(cls) -> str:
        """Template name (e.g., 'Jupyter Template')."""
        ...
    
    @classmethod
    @abstractmethod
    def version(cls) -> str:
        """Semantic version (e.g., '1.0.0')."""
        ...
    
    @classmethod
    @abstractmethod
    def description(cls) -> str:
        """Short description of the template."""
        ...
    
    @classmethod
    @abstractmethod
    def config_model(cls) -> type[BaseModel]:
        """
        Return a Pydantic model that defines the template's configuration schema.
        
        Example:
            class JupyterConfig(BaseModel):
                notebook_name: str
                packages: list[str] = []
            
            return JupyterConfig
        """
        ...
    
    @abstractmethod
    def build(self, config: T) -> 'ApplicationSpec':
        """
        Build ApplicationSpec from validated configuration.
        
        This is the main method that template developers implement.
        
        Args:
            config: Validated configuration object
            
        Returns:
            ApplicationSpec describing the application to deploy
        """
        ...
```

---

## 3. ApplicationSpec

### Definition

```python
# skip_sdk/src/skip_sdk/application_spec.py

from dataclasses import dataclass, field
from typing import Any

@dataclass
class ApplicationSpec:
    """
    Blueprint for an application deployment.
    
    Describes all components and capabilities needed for deployment.
    This is the central data structure returned by Template.build().
    """
    
    components: list['Component'] = field(default_factory=list)
    """Dedizierte Bereitstellungseinheiten (Pods, Services, etc.)."""
    
    capabilities: list['CapabilityRequest'] = field(default_factory=list)
    """Von der Plattform bereitgestellte Dienste."""

@dataclass
class CapabilityRequest:
    """Request for a platform-provided service."""
    
    type: str
    """Capability type (e.g., 'llm-provider', 's3-storage')."""
    
    config: dict[str, Any]
    """Capability-specific configuration."""
```

**Beispiel:**

```python
from skip_sdk import ApplicationSpec, CapabilityRequest
from skip_sdk.components import JupyterNotebook

spec = ApplicationSpec(
    components=[
        JupyterNotebook(
            name="data-science-notebook",
            port=8888,
            packages=["numpy", "pandas", "scikit-learn"],
            cpu="4",
            memory="8Gi"
        )
    ],
    capabilities=[
        CapabilityRequest(
            type="llm-provider",
            config={"model": "gpt-4", "temperature": 0.7}
        )
    ]
)
```

---

## 4. Components

### Verfügbare Component-Typen

#### JupyterNotebook

```python
from dataclasses import dataclass
from skip_sdk.components import Component

@dataclass
class JupyterNotebook(Component):
    """A Jupyter notebook deployment."""
    
    name: str
    """Component name (must be unique within ApplicationSpec)."""
    
    port: int = 8888
    """Port to expose Jupyter."""
    
    packages: list[str] = field(default_factory=list)
    """Python packages to install (e.g., ['numpy', 'pandas'])."""
    
    cpu: str = "1"
    """CPU allocation (e.g., '1', '2', '0.5')."""
    
    memory: str = "1Gi"
    """Memory allocation (e.g., '1Gi', '512Mi')."""
    
    env_vars: dict[str, str] = field(default_factory=dict)
    """Environment variables."""

# Beispiel
notebook = JupyterNotebook(
    name="my-notebook",
    port=8888,
    packages=["numpy", "pandas", "matplotlib"],
    cpu="4",
    memory="8Gi"
)
```

---

#### APIService

```python
@dataclass
class APIService(Component):
    """A REST API service deployment."""
    
    name: str
    port: int = 8000
    image: str = ""
    """Docker image to use (e.g., 'python:3.13-slim')."""
    
    replicas: int = 1
    """Number of pod replicas."""
    
    env_vars: dict[str, str] = field(default_factory=dict)
    resources: dict = field(default_factory=dict)

# Beispiel
api = APIService(
    name="my-api",
    port=8000,
    image="my-fastapi-image:latest",
    replicas=2,
    env_vars={"DEBUG": "false"}
)
```

---

#### Database

```python
@dataclass
class Database(Component):
    """A database service."""
    
    name: str
    type: str  # 'postgresql', 'mongodb', 'mysql'
    port: int
    version: str = "latest"
    storage: str = "10Gi"

# Beispiel
db = Database(
    name="postgres-db",
    type="postgresql",
    port=5432,
    version="15",
    storage="20Gi"
)
```

---

#### CustomComponent

```python
@dataclass
class CustomComponent(Component):
    """For custom workloads not covered by predefined types."""
    
    name: str
    manifest: dict  # Raw Kubernetes manifest
```

---

### Custom Components erstellen

```python
from dataclasses import dataclass
from skip_sdk.components import Component

@dataclass
class RedisCache(Component):
    """Custom Redis cache component."""
    
    name: str
    port: int = 6379
    memory: str = "256Mi"
    replicas: int = 1
    
    # Custom methods
    def get_connection_string(self) -> str:
        return f"redis://localhost:{self.port}"
```

---

## 5. Capabilities

```python
from dataclasses import dataclass
from typing import Any

@dataclass
class CapabilityRequest:
    type: str
    config: dict[str, Any]
```

### Vordefinierte Capabilities

#### LLM Provider

```python
capability = CapabilityRequest(
    type="llm-provider",
    config={
        "model": "gpt-4",
        "temperature": 0.7,
        "max_tokens": 2000,
        "api_key": "${LLM_API_KEY}"  # Reference to secret
    }
)
```

#### S3 Storage

```python
capability = CapabilityRequest(
    type="s3-storage",
    config={
        "bucket": "my-data-bucket",
        "region": "eu-central-1",
        "access_key": "${S3_ACCESS_KEY}",
        "secret_key": "${S3_SECRET_KEY}"
    }
)
```

#### Monitoring

```python
capability = CapabilityRequest(
    type="monitoring",
    config={
        "metrics": ["cpu", "memory", "network"],
        "alerts": {
            "cpu_threshold": 0.9,
            "memory_threshold": 0.85
        }
    }
)
```

---

## 6. Template erstellen: Schritt-für-Schritt

### Schritt 1: Package erzeugen

```bash
cd plugins/templates
uv init --lib mein-template
cd mein-template
uv add skip-sdk
uv sync
```

### Schritt 2: Template-Klasse schreiben

```python
# plugins/templates/mein-template/src/mein_template/__init__.py

from pydantic import BaseModel
from skip_sdk import Template, ApplicationSpec
from skip_sdk.components import JupyterNotebook, Database
from skip_sdk.application_spec import CapabilityRequest

# 1. Define configuration schema
class DataScienceConfig(BaseModel):
    """Configuration for Data Science template."""
    
    notebook_name: str = "data-science-notebook"
    """Name der Jupyter-Umgebung."""
    
    packages: list[str] = ["numpy", "pandas", "scikit-learn"]
    """Installierte Python-Packages."""
    
    cpu: str = "4"
    """CPU-Zuteilung."""
    
    memory: str = "8Gi"
    """Memory-Zuteilung."""
    
    with_database: bool = True
    """PostgreSQL-Datenbank hinzufügen?"""
    
    enable_llm: bool = False
    """LLM-Zugriff aktivieren?"""

# 2. Implement Template class
class DataScienceTemplate(Template):
    """Template for data science projects."""
    
    @classmethod
    def name(cls) -> str:
        return "Data Science Template"
    
    @classmethod
    def version(cls) -> str:
        return "1.0.0"
    
    @classmethod
    def description(cls) -> str:
        return "A template for deploying data science environments with Jupyter and optional database"
    
    @classmethod
    def config_model(cls) -> type[BaseModel]:
        return DataScienceConfig
    
    def build(self, config: DataScienceConfig) -> ApplicationSpec:
        """Build ApplicationSpec from configuration."""
        
        components = []
        capabilities = []
        
        # 1. Always add Jupyter notebook
        components.append(JupyterNotebook(
            name=config.notebook_name,
            packages=config.packages,
            cpu=config.cpu,
            memory=config.memory
        ))
        
        # 2. Conditionally add database
        if config.with_database:
            components.append(Database(
                name="postgres-db",
                type="postgresql",
                port=5432,
                version="15",
                storage="20Gi"
            ))
        
        # 3. Conditionally add LLM capability
        if config.enable_llm:
            capabilities.append(CapabilityRequest(
                type="llm-provider",
                config={
                    "model": "gpt-4",
                    "temperature": 0.7
                }
            ))
        
        return ApplicationSpec(
            components=components,
            capabilities=capabilities
        )
```

### Schritt 3: Package exportieren

```python
# plugins/templates/mein-template/src/mein_template/__init__.py
# (Add at the end)

__all__ = ['DataScienceTemplate', 'DataScienceConfig']
```

### Schritt 4: Tests schreiben

```python
# plugins/templates/mein-template/tests/test_template.py

from pydantic import ValidationError
import pytest
from mein_template import DataScienceTemplate, DataScienceConfig

def test_template_metadata():
    """Test template metadata."""
    assert DataScienceTemplate.name() == "Data Science Template"
    assert DataScienceTemplate.version() == "1.0.0"
    assert "data science" in DataScienceTemplate.description().lower()

def test_config_model():
    """Test configuration model."""
    model = DataScienceTemplate.config_model()
    assert model == DataScienceConfig

def test_build_with_default_config():
    """Test building with default config."""
    template = DataScienceTemplate()
    config = DataScienceConfig()
    spec = template.build(config)
    
    assert len(spec.components) == 2  # Notebook + Database
    assert spec.components[0].name == "data-science-notebook"
    assert spec.components[1].name == "postgres-db"

def test_build_without_database():
    """Test building without database."""
    template = DataScienceTemplate()
    config = DataScienceConfig(with_database=False)
    spec = template.build(config)
    
    assert len(spec.components) == 1  # Only Notebook
    assert len(spec.capabilities) == 0

def test_build_with_llm():
    """Test building with LLM capability."""
    template = DataScienceTemplate()
    config = DataScienceConfig(enable_llm=True)
    spec = template.build(config)
    
    assert len(spec.capabilities) == 1
    assert spec.capabilities[0].type == "llm-provider"

def test_invalid_config():
    """Test validation of invalid config."""
    with pytest.raises(ValidationError):
        DataScienceConfig(cpu="invalid")  # Must be string like "4" or "2"
```

### Schritt 5: README schreiben

```markdown
# Data Science Template

Template for deploying data science environments with Jupyter notebooks.

## Features

- Jupyter notebook environment
- Optional PostgreSQL database
- Optional LLM provider integration

## Configuration

```json
{
    "notebook_name": "my-notebook",
    "packages": ["numpy", "pandas", "scikit-learn"],
    "cpu": "4",
    "memory": "8Gi",
    "with_database": true,
    "enable_llm": true
}
```

## Installation

```bash
uv add --from-path plugins/templates/mein-template
```
```

---

## 7. Template-Lifecycle Diagramm

```mermaid
graph LR
    A["1. Discovery<br/>(DirectoryTemplateProvider)"] -->|finds| B["2. Loading<br/>(Repository)"]
    B -->|stores| C["3. Listed<br/>(API response)"]
    C -->|user selects| D["4. Configuration<br/>(Web UI)"]
    D -->|user submits| E["5. Validation<br/>(Pydantic)"]
    E -->|✓ Valid| F["6. Build<br/>(template.build)"]
    E -->|✗ Invalid| E
    F -->|generates| G["7. ApplicationSpec<br/>(Blueprint)"]
    G -->|deployed as| H["8. Kubernetes<br/>(Production)"]
    
    style A fill:#8b5cf6
    style B fill:#a855f7
    style F fill:#d946ef
    style G fill:#ec4899
    style H fill:#f43f5e
```

---

## 8. Best Practices

### 1. Validierung

```python
from pydantic import BaseModel, Field, validator

class MyConfig(BaseModel):
    port: int = Field(gt=0, le=65535)
    """Port must be valid."""
    
    cpu: str = "1"
    """CPU allocation."""
    
    @validator('cpu')
    def cpu_valid(cls, v):
        valid = ['0.5', '1', '2', '4', '8']
        if v not in valid:
            raise ValueError(f'CPU must be one of {valid}')
        return v
```

### 2. Error Handling

```python
def build(self, config: MyConfig) -> ApplicationSpec:
    try:
        component = JupyterNotebook(...)
        return ApplicationSpec(components=[component])
    except Exception as e:
        logger.error(f"Failed to build template: {e}")
        raise
```

### 3. Documentation

```python
class MyTemplate(Template):
    """
    My Template - A detailed docstring.
    
    This template does X, Y, and Z.
    
    Configuration schema is defined in MyConfig.
    
    Example usage:
        ```python
        config = MyConfig(...)
        template = MyTemplate()
        spec = template.build(config)
        ```
    """
```

### 4. Testing

- Unit Tests für build() Logik
- Integration Tests mit vollständigen Configs
- Validation Tests für fehlerhafte Inputs

---

## 9. Template Discovery Ablauf

```mermaid
sequenceDiagram
    participant Plugin as 🎁 Plugin Directory
    participant Provider as 🔍 DirectoryTemplateProvider
    participant Importer as 📚 Python Importer
    participant Service as 📋 TemplateService
    participant Repo as 💾 Repository

    Provider->>Plugin: Liste Verzeichnis auf
    Plugin-->>Provider: mein-template, other-template
    
    loop Für jedes Plugin
        Provider->>Plugin: Prüfe src/ oder __init__.py
        Plugin-->>Provider: ✓ Found layout
        Provider->>Importer: importlib.import_module
        Importer->>Plugin: Lade __init__.py
        Plugin-->>Importer: ✓ Module loaded
        Importer-->>Provider: Module object
        Provider->>Provider: Extrahiere Template-Klassen
        Provider-->>Service: TemplateDefinition
    end
    
    Service->>Repo: add() für jede TemplateDefinition
    Repo-->>Service: ✓ Stored
```

---

## 10. Checkliste für Template-Entwicklung

- [ ] Template-Klasse extends `Template` base class
- [ ] Implementiert alle Abstract Methods:
  - [ ] `name()`
  - [ ] `version()`
  - [ ] `description()`
  - [ ] `config_model()`
  - [ ] `build()`
- [ ] Config-Schema als Pydantic BaseModel
- [ ] Unit Tests für `build()` Logik
- [ ] Validierung für alle Config-Felder
- [ ] README mit Beispielen
- [ ] Doku für Components & Capabilities
- [ ] Error Handling & Logging
- [ ] Workspace-Integration in `pyproject.toml`

---

## Schnellstart-Checkliste

```bash
# 1. Create package
cd plugins/templates && uv init --lib my-template

# 2. Add SDK
cd my-template && uv add skip-sdk

# 3. Implement template
vim src/my_template/__init__.py

# 4. Test locally
uv sync
uv run python -m pytest tests/

# 5. API discovers automatically
# (next time API starts or when manually reloaded)
```

---

**Siehe auch:**
- [Backend API](03_Backend_API.md)
- [Komponenten-Übersicht](02_Komponenten.md)
- [Entwicklung](07_Entwicklung.md)

**Letzte Aktualisierung:** 2026-06-15
