from pydantic import BaseModel

from skip_core.component import Component


class MockComponentConfig(BaseModel):
    replicas: int = 1


class MockComponent(Component[MockComponentConfig]):
    type_name = "mock-component"
    config_model = MockComponentConfig


def test_component_is_a_pure_metadata_class():
    # Component beschreibt bewusst nur Metadaten einer Komponente (Typname, Version, Config-Schema).
    # Das eigentliche Rendern übernimmt render_component() zusammen mit einem RenderServic.
    # Component selbst hat dafür keine Abhängigkeit auf ports.py.
    assert MockComponent.type_name == "mock-component"
    assert MockComponent.config_model is MockComponentConfig


def test_component_version_defaults_to_0_1_0():
    assert MockComponent.version == "0.1.0"
    assert MockComponent.description is None
    assert MockComponent.image is None