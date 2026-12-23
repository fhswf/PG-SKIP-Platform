import pytest
from pydantic import ValidationError

from skip_platform.capabilities.http_exposure.models import HTTP_EXPOSURE
from skip_platform.capabilities.llm_inference.models import LLM_INFERENCE
from skip_platform.capabilities.models import CapabilityDefinition, CapabilityParameters
from skip_platform.capabilities.postgresql.models import POSTGRESQL
from skip_platform.capabilities.registry import CapabilityRegistry


def test_register_definition_without_provider():
    registry = CapabilityRegistry()
    registry.register(HTTP_EXPOSURE)
    registry.register(LLM_INFERENCE)

    assert [d.name for d in registry.list_definitions()] == ["http-exposure", "llm-inference"]

    with pytest.raises(KeyError):
        registry.get_provider("llm-inference")


def test_register_with_provider():
    registry = CapabilityRegistry()
    definition = CapabilityDefinition(
        name="a", description="", parameters_model=CapabilityParameters
    )
    provider = object()

    registry.register(definition, provider)  # type: ignore[arg-type]

    assert registry.get_definition("a") is definition
    assert registry.get_provider("a") is provider


def test_unknown_definition():
    with pytest.raises(KeyError):
        CapabilityRegistry().get_definition("nope")


@pytest.mark.parametrize(
    ("definition", "parameters"),
    [
        (POSTGRESQL, {"extensions": ["bad name"]}),
        (POSTGRESQL, {"database": "x"}),
        (LLM_INFERENCE, {"models": []}),
    ],
)
def test_parameter_models_reject_invalid(definition, parameters):
    with pytest.raises(ValidationError):
        definition.parameters_model.model_validate(parameters)
