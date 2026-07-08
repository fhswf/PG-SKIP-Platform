import pytest
from pydantic import BaseModel, ValidationError

from skip_core.application_spec import ApplicationSpec, ComponentSpec, ContractBindingSpec
from skip_core.compilation import CompiledComponent, InvalidBindingError, compile_application
from skip_core.component import Component
from skip_core.registry import ComponentNotRegisteredError, ComponentRegistry


class MockComponentConfig(BaseModel):
    replicas: int = 1


class MockComponent(Component[MockComponentConfig]):
    type_name = "mock-component"
    config_model = MockComponentConfig


def _registry() -> ComponentRegistry:
    registry = ComponentRegistry()
    registry.register(MockComponent)
    return registry


def test_compile_application_resolves_components_and_validates_config():
    spec = ApplicationSpec(
        name="ExampleApp",
        components=[
            ComponentSpec(name="chat", component_type="mock-component", config={"replicas": 3}),
        ],
    )

    compiled = compile_application(spec, registry=_registry())

    # component_type wird von einem String zu der tatsächlichen Component-Klasse aufgelöst und die rohe
    # config zu einer validierten config_model-Instanz.
    assert compiled.name == "ExampleApp"
    assert compiled.components == (
        CompiledComponent(
            instance_name="chat",
            component_type=MockComponent,
            config=MockComponentConfig(replicas=3),
        ),
    )


def test_compile_application_raises_on_unknown_component_type():
    spec = ApplicationSpec(
        name="ExampleApp",
        components=[
            ComponentSpec(name="chat", component_type="does-not-exist", config={}),
        ],
    )

    # Ungültige (nicht registrierte) component_types müssen beim Kompilieren abgelehnt werden, nicht erst
    # später beim Rendern.
    with pytest.raises(ComponentNotRegisteredError):
        compile_application(spec, registry=_registry())


def test_compile_application_raises_on_invalid_component_config():
    spec = ApplicationSpec(
        name="ExampleApp",
        components=[
            ComponentSpec(name="chat", component_type="mock-component", config={"replicas": "not-a-number"}),
        ],
    )

    # Ebenso werden Konfigurationen, die nicht zum config_model der Komponente passen, sofort abgelehnt.
    with pytest.raises(ValidationError):
        compile_application(spec, registry=_registry())


def test_compile_application_accepts_binding_between_existing_components():
    spec = ApplicationSpec(
        name="ExampleApp",
        components=[
            ComponentSpec(name="gateway", component_type="mock-component", config={}),
            ComponentSpec(name="chat", component_type="mock-component", config={}),
        ],
        bindings=[
            ContractBindingSpec(consumer="chat", requirement="llm", provider="gateway"),
        ],
    )

    compiled = compile_application(spec, registry=_registry())

    assert compiled.bindings == (
        ContractBindingSpec(consumer="chat", requirement="llm", provider="gateway"),
    )


def test_compile_application_raises_on_binding_to_unknown_consumer():
    spec = ApplicationSpec(
        name="ExampleApp",
        components=[
            ComponentSpec(name="gateway", component_type="mock-component", config={}),
        ],
        bindings=[
            ContractBindingSpec(consumer="chat", requirement="llm", provider="gateway"),
        ],
    )

    # "chat" wurde nirgends als Komponente deklariert. Entsprechend muss ein Fehler beim Kompilieren entstehen
    with pytest.raises(InvalidBindingError):
        compile_application(spec, registry=_registry())


def test_compile_application_raises_on_binding_to_unknown_provider():
    spec = ApplicationSpec(
        name="ExampleApp",
        components=[
            ComponentSpec(name="chat", component_type="mock-component", config={}),
        ],
        bindings=[
            ContractBindingSpec(consumer="chat", requirement="llm", provider="gateway"),
        ],
    )

    with pytest.raises(InvalidBindingError):
        compile_application(spec, registry=_registry())