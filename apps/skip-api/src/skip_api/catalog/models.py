from typing import Any, Literal

from pydantic import BaseModel, Field


class CapabilityCondition(BaseModel):
    parameter: str
    values: list[Any]

    def matches(self, configuration: dict[str, Any]) -> bool:
        return configuration.get(self.parameter) in self.values


class CapabilityRequirement(BaseModel):
    type: str
    parameters: dict[str, Any] = Field(default_factory=dict)

    parameter_bindings: dict[str, str] = Field(
        default_factory=dict,
        alias="parametersFrom",
    )

    # Ohne Bedingung wird die Capability immer angefordert
    when: CapabilityCondition | None = None


class ResolvedCapability(BaseModel):
    type: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class AppTemplate(BaseModel):
    id: str
    name: str
    description: str
    version: str

    defaults: dict[str, Any]
    configuration_schema: dict[str, Any]

    capabilities: dict[str, CapabilityRequirement] = (
        Field(default_factory=dict)
    )


class ConfigurationError(BaseModel):
    path: list[str | int]
    message: str


class ConfigurationResult(BaseModel):
    valid: bool
    values: dict[str, Any]
    errors: list[ConfigurationError] = Field(default_factory=list)

    capabilities: dict[str, ResolvedCapability] = (
        Field(default_factory=dict)
    )


class Option(BaseModel):
    value: str
    label: str


class OptionSource(BaseModel):
    provider: str
    resource: str
    filters: dict[str, Any] = Field(default_factory=dict)


class ChartReference(BaseModel):
    source: Literal["local"] = "local"
    name: str
    version: str


class InstantiationPlan(BaseModel):
    template_id: str
    template_version: str

    chart: ChartReference

    configuration: dict[str, Any]

    capabilities: dict[str, ResolvedCapability] = (
        Field(default_factory=dict)
    )
