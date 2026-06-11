import pytest
from pydantic import BaseModel, ValidationError

from skip_template_sdk.application_spec import ApplicationSpec
from skip_template_sdk.template import Template


class SampleConfig(BaseModel):
    """Test configuration model."""

    param1: str
    param2: int = 42


class TestTemplate(Template):
    """Concrete implementation of Template for testing."""

    name = "test-template"
    version = "1.0.0"
    description = "A test template"
    config_model = SampleConfig

    def build(self, config: SampleConfig) -> ApplicationSpec:
        """Build application spec from config."""
        return ApplicationSpec()


def test_template_abstract_methods():
    """Test that Template has the required abstract methods."""
    template = TestTemplate()

    assert hasattr(template, "name")
    assert hasattr(template, "version")
    assert hasattr(template, "description")
    assert hasattr(template, "config_model")
    assert hasattr(template, "build")
    assert callable(template.build)


def test_template_build_method():
    """Test that the build method returns an ApplicationSpec."""
    template = TestTemplate()
    config = SampleConfig(param1="test-value")

    result = template.build(config)

    assert isinstance(result, ApplicationSpec)


def test_template_config_validation():
    """Test that config is validated using the config_model."""
    template = TestTemplate()

    # Valid config should work
    valid_config = SampleConfig(param1="valid")
    result = template.build(valid_config)
    assert isinstance(result, ApplicationSpec)

    with pytest.raises(ValidationError):
        invalid_data = {"param1": 123}  # Wrong type for param1
        invalid_config = SampleConfig(**invalid_data)
