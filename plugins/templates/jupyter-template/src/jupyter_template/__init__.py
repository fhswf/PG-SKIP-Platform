from pydantic import BaseModel
from skip_sdk import Template, ApplicationSpec
from skip_sdk.components import JupyterNotebook

# 1. Wir nutzen ein reines Config-Model ohne das API-Wrapper-Feld `config`.
class JupyterNotebookConfig(BaseModel):
    app_name: str
    cpu_cores: str = "1"
    memory_limit: str = "2Gi"
    extra_packages: list[str] = []

# 2. Wir übergeben die korrekte Config an die Generic-Basisklasse
class JupyterNotebookTemplate(Template[JupyterNotebookConfig]):
    
    @classmethod
    def name(cls) -> str:
        return "jupyter-notebook"

    @classmethod
    def version(cls) -> str:
        return "0.1.0"

    @classmethod
    def description(cls) -> str:
        return "Das ist mein erstes jupyter notebbok template"

    # 3. Wir verweisen auf die richtige Config-Klasse
    @classmethod
    def config_model(cls) -> type[JupyterNotebookConfig]:
        return JupyterNotebookConfig

    def build(self, config: JupyterNotebookConfig) -> ApplicationSpec:
        notebook_komponente = JupyterNotebook(
            name=config.app_name,
            cpu=config.cpu_cores,
            memory=config.memory_limit,
            packages=config.extra_packages
        )
        
        return ApplicationSpec(components=[notebook_komponente])