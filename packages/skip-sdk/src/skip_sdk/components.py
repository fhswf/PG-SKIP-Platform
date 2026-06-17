from dataclasses import dataclass
from typing import Optional


@dataclass
class Component:
    """
    Base component model.
    """

    name: str
    """ The name of the component """


@dataclass
class JupyterNotebook(Component):
    """
    Example jupyter notebook component.
    """

    port: int = 8000
    packages: Optional[list[str]] = None
    cpu: str = "1"
    memory: str = "2Gi"
    template_name: str = "jupyter.yaml.j2" #Dateiformat für die Templatevorlage mit Jinja2 Platzhaltern
