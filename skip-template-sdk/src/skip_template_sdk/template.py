from abc import ABC, abstractmethod
from typing import Generic, TypeVar

from pydantic import BaseModel

from skip_template_sdk.application_spec import ApplicationSpec

T = TypeVar("T", bound=BaseModel)


class Template(ABC, Generic[T]):
    """
    Base class for all templates
    """

    name: str
    version: str
    description: str

    config_model: type[T]

    @abstractmethod
    def build(self, config: T) -> ApplicationSpec:
        """
        Build application specs from validated config
        """
        pass
