from abc import ABC, abstractmethod
from typing import ClassVar, TypeVar, Generic, Sequence, Mapping, Any, cast

from pydantic import BaseModel

from skip_core.dependencies import ContractRequirement
from skip_sdk.components import Component

ConfigT = TypeVar("ConfigT", bound=BaseModel)

class Template(ABC, Generic[ConfigT]):
    """
    Ein Template ist unserer Schnittstelle in Richtung Nutzer. Nutzer können Templates konfigurieren und dann deployen.
    Templates definieren die benötigten Komponenten und Platform Services.
    Ein Template wird immer als ein Pod deployt.
    """

    name: ClassVar[str]
    description: ClassVar[str]
    version: ClassVar[str] = "0.1.0"

    capabilities: ClassVar[tuple[ContractRequirement, ...]]
    """ Die von der Plattform benötigten ressourcen wie z.B. S3 Speicher """

    components: Sequence[Component]
    """ Die dedizierten Komponenten des Templates (Container) """

    @classmethod
    @abstractmethod
    def config_model(cls) -> type[ConfigT]:
        """Gibt das Konfigurationsmodell des Templates zurück."""
        raise NotImplementedError

    @classmethod
    def validate_config(
        cls,
        value: Mapping[str, Any] | BaseModel,
    ) -> ConfigT:
        if isinstance(value, cls.config_model()):
            return cast(ConfigT, value)

        if isinstance(value, BaseModel):
            value = value.model_dump(mode="python")

        return cast(
            ConfigT,
            cls.config_model().model_validate(value),
        )

    @classmethod
    def config_schema(cls) -> dict[str, Any]:
        """JSON-Schema für REST-API und Benutzeroberflächen."""

        return cls.config_model().model_json_schema()