from typing import Any

from pydantic import Field, model_validator

from ..models import CapabilityDefinition, CapabilityParameters


class LLMInferenceParameters(CapabilityParameters):
    """Modelle, die der virtuelle Key nutzen darf."""

    models: list[str] = Field(min_length=1)

    @model_validator(mode="before")
    @classmethod
    def _single_model(cls, data: Any) -> Any:
        # Der Katalog bindet genau ein Modell (`model`), Claims duerfen mehrere
        # (`models`) anfordern.
        if isinstance(data, dict) and "model" in data and "models" not in data:
            data = {**data, "models": [data["model"]]}
            del data["model"]

        return data


LLM_INFERENCE = CapabilityDefinition(
    name="llm-inference",
    description="Zugriff auf Sprachmodelle über das LLM-Gateway",
    parameters_model=LLMInferenceParameters,
)
