"""Rendert die Workflow-Templates (Angebotsprozess, Serviceanfrage) mit dem echten Renderer."""

from pathlib import Path

import pytest
import yaml

from deploy.errors import InvalidDeploymentError
from deploy.render import AppsUrlSettings, render_application
from templates.model import AppTemplate

TEMPLATES = Path(__file__).resolve().parents[3] / "templates"


@pytest.fixture(params=["serviceanfrage", "angebotsprozess"])
def workflow_template(request):
    document = TEMPLATES / request.param / "template.yaml"
    return AppTemplate.model_validate(yaml.safe_load(document.read_text(encoding="utf-8")))


def render(template, **values):
    # Simulate an enabled public gateway: the web UI gets an ingress and app URL.
    return render_application(
        template,
        app_name="workflow",
        raw_values=values,
        namespace="employees",
        urls=AppsUrlSettings(domain="apps.example.test", port="8080"),
    )


def test_explicitly_disabled_llm_keeps_application_usable(workflow_template):
    result = render(workflow_template, llmAccess="false")
    component = result.components[0]
    env = {entry["name"]: entry for entry in component.spec["env"]}

    assert result.claims == []
    assert env["LITELLM_ENABLED"]["value"] == "false"
    assert env["LITELLM_MODEL"]["value"] == "mistral-small"
    assert "LITELLM_API_KEY" not in env
    assert "LITELLM_BASE_URL" not in env
    assert env["SMTP_HOST"]["value"] == "disabled"
    assert component.spec["ingress"] == {
        "enabled": True,
        "host": "workflow.employees.apps.example.test",
        "className": "traefik",
        "portName": "web",
    }
    assert component.url == "http://workflow.employees.apps.example.test:8080"
    assert component.spec["servicePorts"] == [
        {"name": "web", "port": 8080, "targetPort": "http"}
    ]
    assert env["DATA_DIR"]["value"] == "/data"
    assert component.spec["storage"]["enabled"] is True
    assert component.spec["volumeMounts"] == [{"name": "data", "mountPath": "/data"}]


@pytest.mark.parametrize("model", ["mistral-small", "mistral-large"])
@pytest.mark.parametrize(
    "access",
    [pytest.param({}, id="default"), pytest.param({"llmAccess": "true"}, id="enabled")],
)
def test_default_and_enabled_llm_bind_endpoint_and_key_from_selected_claim(
    workflow_template, model, access
):
    result = render(workflow_template, llmModel=model, **access)
    env = {entry["name"]: entry for entry in result.components[0].spec["env"]}

    assert len(result.claims) == 1
    claim = result.claims[0]
    assert claim.name == "workflow-llm"
    assert claim.type == "llm-access"
    assert claim.properties == {"models": [model]}
    assert env["LITELLM_ENABLED"]["value"] == "true"
    assert env["LITELLM_MODEL"]["value"] == model
    for variable, key in [("LITELLM_BASE_URL", "endpoint"), ("LITELLM_API_KEY", "api-key")]:
        assert env[variable]["valueFrom"] == {
            "secretKeyRef": {"name": "workflow-llm-credentials", "key": key}
        }
        assert "value" not in env[variable]
    assert result.components[0].spec["ingress"]["enabled"] is True


def test_existing_deployment_settings_remain_configurable(workflow_template):
    result = render(
        workflow_template,
        image="registry.example.test/workflow:custom",
        defaultUser="team@example.test",
        storageSize="30Gi",
        smtpHost="smtp.example.test",
        smtpPort="2525",
        smtpFrom="team@example.test",
        smtpStartTls="false",
    )
    component = result.components[0]
    env = {
        entry["name"]: entry["value"]
        for entry in component.spec["env"]
        if "value" in entry
    }

    assert component.spec["image"] == "registry.example.test/workflow:custom"
    assert component.spec["storage"] == {"enabled": True, "size": "30Gi"}
    assert env["DEFAULT_USER"] == "team@example.test"
    assert env["SMTP_HOST"] == "smtp.example.test"
    assert env["SMTP_PORT"] == "2525"
    assert env["SMTP_FROM"] == "team@example.test"
    assert env["SMTP_STARTTLS"] == "false"


def test_unknown_model_alias_is_rejected(workflow_template):
    with pytest.raises(InvalidDeploymentError):
        render(workflow_template, llmAccess=True, llmModel="chat-model")
