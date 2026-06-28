from abc import ABC, abstractmethod
from typing import Generic, TypeVar

from pydantic import BaseModel

from skip_sdk.application_spec import ApplicationSpec, ApplicationConfiguration

ConfigT = TypeVar("ConfigT", bound=ApplicationConfiguration)


class Template(ABC, Generic[ConfigT]):
    """
    Base class for all AI application templates.
    """

    @classmethod
    @abstractmethod
    def name(cls) -> str:
        """Human-readable template name."""
        raise NotImplementedError

    @classmethod
    @abstractmethod
    def version(cls) -> str:
        """Template version."""
        raise NotImplementedError

    @classmethod
    @abstractmethod
    def description(cls) -> str:
        """Template description."""
        raise NotImplementedError

    @classmethod
    @abstractmethod
    def config_model(cls) -> type[ConfigT]:
        """Pydantic config model used by this template."""
        raise NotImplementedError

    @abstractmethod
    def build(self, config: ConfigT) -> ApplicationSpec:
        """
        Build an ApplicationSpec from validated config.
        """
        raise NotImplementedError
