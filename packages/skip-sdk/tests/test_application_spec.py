"""Tests for ApplicationSpec and related models."""

from skip_template_sdk.application_spec import ApplicationSpec, CapabilityRequest
from skip_template_sdk.components import Component, JupyterNotebook


def test_capability_request_creation():
    """Test creating a capability request."""
    capability = CapabilityRequest(
        type="llm-provider", config={"model": "gpt-4", "api_key": "test-key"}
    )

    assert capability.type == "llm-provider"
    assert capability.config == {"model": "gpt-4", "api_key": "test-key"}


def test_application_spec_creation():
    """Test creating an application spec with components and capabilities."""
    # Create components
    notebook = JupyterNotebook(
        name="test-notebook",
        port=8888,
        packages=["numpy", "pandas"],
        cpu="2",
        memory="4Gi",
    )

    # Create capabilities
    llm_capability = CapabilityRequest(type="llm-provider", config={"model": "gpt-4"})

    storage_capability = CapabilityRequest(
        type="s3-storage", config={"bucket": "my-bucket"}
    )

    # Create application spec
    app_spec = ApplicationSpec(
        components=[notebook], capabilities=[llm_capability, storage_capability]
    )

    assert len(app_spec.components) == 1
    assert len(app_spec.capabilities) == 2
    assert app_spec.components[0].name == "test-notebook"
    assert app_spec.capabilities[0].type == "llm-provider"
    assert app_spec.capabilities[1].type == "s3-storage"


def test_application_spec_defaults():
    """Test that ApplicationSpec initializes with empty lists by default."""
    app_spec = ApplicationSpec()

    assert app_spec.components == []
    assert app_spec.capabilities == []


def test_component_base_class():
    """Test the base Component class."""
    component = Component(name="test-component")

    assert component.name == "test-component"


def test_jupyter_notebook_component():
    """Test JupyterNotebook component with all fields."""
    notebook = JupyterNotebook(
        name="data-science-notebook",
        port=8888,
        packages=["numpy", "pandas", "matplotlib"],
        cpu="4",
        memory="8Gi",
    )

    assert notebook.name == "data-science-notebook"
    assert notebook.port == 8888
    assert notebook.packages == ["numpy", "pandas", "matplotlib"]
    assert notebook.cpu == "4"
    assert notebook.memory == "8Gi"


def test_jupyter_notebook_defaults():
    """Test JupyterNotebook component with default values."""
    notebook = JupyterNotebook(name="default-notebook")

    assert notebook.name == "default-notebook"
    assert notebook.port == 8000
    assert notebook.packages is None
    assert notebook.cpu == "1"
    assert notebook.memory == "2Gi"
