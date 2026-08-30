import shutil
from pathlib import Path

import pytest
import yaml
from jsonschema import ValidationError

from skip_template import (
    load_template,
    render_catalog,
    render_manifests,
    validate_config,
    validate_template,
)

TEMPLATES = Path(__file__).parents[3] / "templates"
JUPYTER = TEMPLATES / "jupyter"
MARIMO = TEMPLATES / "marimo"
OPENWEBUI = TEMPLATES / "openwebui"


@pytest.mark.parametrize(
    "path", [JUPYTER, MARIMO, OPENWEBUI], ids=["jupyter", "marimo", "openwebui"]
)
def test_bundled_templates_are_valid(path):
    validate_template(load_template(path))


def test_valid_jupyter_config():
    template = load_template(JUPYTER)
    validate_config(template, {"variant": "datascience", "storageSize": "20Gi"})


def test_unknown_variant_is_rejected():
    template = load_template(JUPYTER)
    with pytest.raises(ValidationError):
        validate_config(template, {"variant": "huge"})


def test_unknown_config_field_is_rejected():
    template = load_template(JUPYTER)
    with pytest.raises(ValidationError):
        validate_config(template, {"variant": "minimal", "gpu": True})


def _copy_template(tmp_path: Path) -> Path:
    target = tmp_path / "jupyter"
    shutil.copytree(JUPYTER, target)
    return target


def test_config_field_missing_in_rgd_is_rejected(tmp_path):
    root = _copy_template(tmp_path)
    template_file = root / "template.yaml"
    document = yaml.safe_load(template_file.read_text())
    schema = document["spec"]["configuration"]["schema"]
    schema["properties"]["gpu"] = {"type": "boolean"}
    template_file.write_text(yaml.safe_dump(document))

    with pytest.raises(ValueError, match="gpu"):
        validate_template(load_template(root))


def test_file_reference_must_stay_inside_template(tmp_path):
    root = _copy_template(tmp_path)
    template_file = root / "template.yaml"
    document = yaml.safe_load(template_file.read_text())
    document["spec"]["resources"] = {"file": "../outside.yaml"}
    template_file.write_text(yaml.safe_dump(document))
    (tmp_path / "outside.yaml").write_text("apiVersion: kro.run/v1alpha1")

    with pytest.raises(ValueError, match="inside the template directory"):
        validate_template(load_template(root))


def test_missing_description_file_is_rejected(tmp_path):
    root = _copy_template(tmp_path)
    (root / "README.md").unlink()

    with pytest.raises(FileNotFoundError):
        validate_template(load_template(root))


def test_render_catalog_bridges_to_cluster_model():
    template = load_template(JUPYTER)
    validate_template(template)
    catalog = render_catalog(template)

    assert catalog["apiVersion"] == "platform.skip.de/v1alpha1"
    assert catalog["kind"] == "AppTemplate"
    assert catalog["metadata"]["name"] == "jupyter-notebook"

    spec = catalog["spec"]
    assert spec["displayName"] == "Jupyter Notebook"
    assert spec["version"] == "1.0.0"
    assert spec["templateRef"] == {
        "apiVersion": "kro.run/v1alpha1",
        "kind": "JupyterNotebook",
    }
    assert spec["category"] == "development"
    assert "Jupyter" in spec["description"]
    assert spec["icon"]["svg"].lstrip().startswith("<")
    assert spec["formHints"]["hidden"] == ["tokenSecretRef"]
    assert spec["provisioning"]["tokenSecrets"][0]["specField"] == "tokenSecretRef"


def test_capability_request_must_target_existing_spec_field(tmp_path):
    root = _copy_template(tmp_path)
    template_file = root / "template.yaml"
    document = yaml.safe_load(template_file.read_text())
    document["spec"]["capabilities"] = [{"uses": "llm", "specField": "llm"}]
    template_file.write_text(yaml.safe_dump(document))

    with pytest.raises(ValueError, match="'llm' does not exist"):
        validate_template(load_template(root))


def test_injected_spec_field_collision_is_rejected(tmp_path):
    root = _copy_template(tmp_path)
    template_file = root / "template.yaml"
    document = yaml.safe_load(template_file.read_text())
    document["spec"]["capabilities"] = [
        {"uses": "llm", "specField": "tokenSecretRef"}
    ]
    template_file.write_text(yaml.safe_dump(document))

    with pytest.raises(ValueError, match="injected twice"):
        validate_template(load_template(root))


def test_render_catalog_passes_capabilities_through():
    template = load_template(OPENWEBUI)
    validate_template(template)
    catalog = render_catalog(template)

    assert catalog["spec"]["capabilities"] == [{"uses": "llm", "specField": "llm"}]
    assert catalog["spec"]["templateRef"]["kind"] == "OpenWebUI"
    assert catalog["spec"]["formHints"]["hidden"] == ["llm"]


def test_render_manifests_returns_rgd_then_catalog():
    template = load_template(JUPYTER)
    rgd, catalog = render_manifests(template)
    assert rgd["kind"] == "ResourceGraphDefinition"
    assert catalog["kind"] == "AppTemplate"
