from pathlib import Path

import pytest
import yaml
from jsonschema import ValidationError

from skip_template import load_capability, render_capability, validate_capability

LITELLM = Path(__file__).parents[3] / "capabilities" / "litellm"


def test_litellm_capability_is_valid():
    validate_capability(load_capability(LITELLM))


def test_render_litellm_capability():
    capability = load_capability(LITELLM)
    validate_capability(capability)
    rendered = render_capability(capability)

    assert rendered["apiVersion"] == "platform.skip.de/v1alpha1"
    assert rendered["kind"] == "Capability"
    assert rendered["metadata"]["name"] == "litellm"

    spec = rendered["spec"]
    assert spec["displayName"] == "LiteLLM"
    assert spec["provides"] == "llm"
    assert spec["binding"]["baseUrl"].startswith("http://litellm.platform-system")
    assert spec["binding"]["apiKeySecret"] == {
        "namespace": "platform-system",
        "name": "platform-env",
        "key": "LITELLM_MASTER_KEY",
    }


def test_capability_without_binding_is_rejected(tmp_path):
    document = yaml.safe_load((LITELLM / "capability.yaml").read_text())
    del document["spec"]["binding"]
    target = tmp_path / "capability.yaml"
    target.write_text(yaml.safe_dump(document))

    with pytest.raises(ValidationError):
        validate_capability(load_capability(tmp_path))
