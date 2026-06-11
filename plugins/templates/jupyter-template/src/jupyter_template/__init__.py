from typing import Generic, Protocol

from pydantic import BaseModel
from skip_sdk import ApplicationSpec, Template


class JupyterNotebookConfig(BaseModel):
    app_name: str


class JupyterNotebookTemplate(Template[JupyterNotebookConfig]):
    @classmethod
    def name(cls) -> str:
        return "Jupyter Notebook"

    @classmethod
    def version(cls) -> str:
        return "0.2.0"

    @classmethod
    def description(cls) -> str:
        return "Das ist mein erstes Template"

    def build(self, config: JupyterNotebookConfig) -> ApplicationSpec:
        # Wir geben jetzt ein leeres Template zurück. Das sollte
        # natürlich später nicht so sein...
        return ApplicationSpec()
