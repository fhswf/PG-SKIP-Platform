from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ComponentSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    component_type: str
    config: dict[str, Any] = Field(default_factory=dict)


class ContractBindingSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consumer: str
    requirement: str

    provider: str
    provision: str = "default"


class ApplicationSpec(BaseModel):
    """ Beschreibung einer deploybaren Anwendung."""

    model_config = ConfigDict(extra="forbid")

    name: str
    components: list[ComponentSpec]
    bindings: list[ContractBindingSpec] = Field(
        default_factory=list,
    )

    @model_validator(mode="after")
    def validate_unique_component_names(
        self,
    ) -> "ApplicationSpec":
        names = [
            component.name
            for component in self.components
        ]

        duplicates = {
            name
            for name in names
            if names.count(name) > 1
        }

        if duplicates:
            formatted = ", ".join(sorted(duplicates))
            raise ValueError(
                f"Doppelte Komponenteninstanzen: {formatted}"
            )

        return self