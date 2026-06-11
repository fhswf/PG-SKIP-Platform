# Skip Template SDK

Ein Python-SDK zum Erstellen von Vorlagen für die Bereitstellung von KI-Anwendungen auf Kubernetes.

## Übersicht

Das Skip Template SDK ermöglicht Entwicklern, wiederverwendbare Vorlagen für KI-Anwendungen zu erstellen, die dann von der Skip-Plattform in Kubernetes-Manifesten gerendert, als Container-Images gebaut und im Cluster bereitgestellt werden.

## Installation

```bash
git clone https://github.com/your-repo/skip-template-sdk.git
cd skip-template-sdk

# Installieren der Abhängigkeiten mit uv
uv sync
```

## Grundkonzepte

### 1. ApplicationSpec

Die `ApplicationSpec` ist das zentrale Modell, das Ihre Anwendung beschreibt. Sie besteht aus:

- **Komponenten**: Dedizierte Bereitstellungseinheiten (z. B. Jupyter-Notebooks, API-Services)
- **Fähigkeiten**: Von der Plattform bereitgestellte Dienste (z. B. LLM-Anbieter, S3-Speicher)

### 2. Komponenten

Grundlegende Bausteine Ihrer Anwendung:

```python
from skip_template_sdk.components import JupyterNotebook

# Ein Jupyter-Notebook erstellen
notebook = JupyterNotebook(
    name="mein-notebook",
    port=8888,
    packages=["numpy", "pandas", "matplotlib"],
    cpu="2",
    memory="4Gi"
)
```

### 3. Fähigkeiten

Dienste, die von der Plattform bereitgestellt werden:

```python
from skip_template_sdk.application_spec import CapabilityRequest

# Eine LLM-Fähigkeit anfordern
llm_capability = CapabilityRequest(
    type="llm-provider",
    config={
        "model": "gpt-4",
        "api_key": "Ihr-API-Schlüssel"
    }
)
```

### 4. Vorlagen

Vorlagen definieren, wie Konfigurationen in ApplicationSpecs umgewandelt werden:

```python
from pydantic import BaseModel
from skip_template_sdk.template import Template
from skip_template_sdk.application_spec import ApplicationSpec

class MeineKonfiguration(BaseModel):
    notebook_name: str
    port: int = 8888

class MeineVorlage(Template):
    name = "meine-ai-vorlage"
    version = "1.0.0"
    description = "Eine Vorlage für meine KI-Anwendung"
    config_model = MeineKonfiguration
    
    def build(self, config: MeineKonfiguration) -> ApplicationSpec:
        notebook = JupyterNotebook(
            name=config.notebook_name,
            port=config.port
        )
        
        return ApplicationSpec(
            components=[notebook],
            capabilities=[]
        )
```

## Schnellstart

### 1. Eine einfache Vorlage erstellen

```python
# meine_vorlage.py
from pydantic import BaseModel
from skip_template_sdk.template import Template
from skip_template_sdk.application_spec import ApplicationSpec
from skip_template_sdk.components import JupyterNotebook

class DataScienceConfig(BaseModel):
    notebook_name: str = "data-science-notebook"
    packages: list[str] = ["numpy", "pandas", "scikit-learn"]

class DataScienceTemplate(Template):
    name = "data-science-template"
    version = "1.0.0"
    description = "Eine Vorlage für Data-Science-Projekte"
    config_model = DataScienceConfig
    
    def build(self, config: DataScienceConfig) -> ApplicationSpec:
        notebook = JupyterNotebook(
            name=config.notebook_name,
            packages=config.packages,
            cpu="4",
            memory="8Gi"
        )
        
        return ApplicationSpec(components=[notebook])
```

### 2. Die Vorlage verwenden

```python
# main.py
from meine_vorlage import DataScienceTemplate, DataScienceConfig

# Konfiguration erstellen
config = DataScienceConfig(
    notebook_name="mein-datenprojekt",
    packages=["numpy", "pandas", "matplotlib", "seaborn"]
)

# Vorlage instanziieren
template = DataScienceTemplate()

# ApplicationSpec erstellen
app_spec = template.build(config)

print(f"Erstellte Komponenten: {len(app_spec.components)}")
print(f"Notebook-Name: {app_spec.components[0].name}")
```

### 3. Ausführen

```bash
uv run python main.py
```

## Tests

Das SDK enthält umfassende Tests, um die Funktionalität zu gewährleisten:

```bash
# Tests ausführen
uv run python -m pytest tests/ -v
```

## Erweiterte Nutzung

### Benutzerdefinierte Komponenten

```python
from dataclasses import dataclass
from skip_template_sdk.components import Component

@dataclass
class FastAPIService(Component):
    """Benutzerdefinierter API-Service"""
    port: int = 8000
    replicas: int = 2
    image: str = "my-fastapi-image:latest"
    env_vars: dict = None
```

### Komplexe Fähigkeiten

```python
from skip_template_sdk.application_spec import CapabilityRequest

# Mehrere Fähigkeiten kombinieren
capabilities = [
    CapabilityRequest(
        type="llm-provider",
        config={"model": "gpt-4", "temperature": 0.7}
    ),
    CapabilityRequest(
        type="s3-storage",
        config={"bucket": "mein-daten-bucket", "region": "eu-central-1"}
    ),
    CapabilityRequest(
        type="monitoring",
        config={"metrics": ["cpu", "memory", "gpu"], "alerts": {"cpu_threshold": 0.9}}
    )
]
```

## Architektur

```mermaid
graph TD
    A[Template] -->|build()| B[ApplicationSpec]
    B --> C[Components]
    B --> D[Capabilities]
    C --> E[JupyterNotebook]
    C --> F[APIService]
    C --> G[Database]
    D --> H[LLMProvider]
    D --> I[Storage]
    D --> J[Monitoring]
```
