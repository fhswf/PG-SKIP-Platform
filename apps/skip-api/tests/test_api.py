import pytest
from fastapi.testclient import TestClient

from skip_api.applications.dependencies import get_application_service
from skip_api.applications.provisioner import ProvisioningError
from skip_api.applications.repository import InMemoryApplicationRepository
from skip_api.applications.service import ApplicationService
from skip_api.catalog.dependencies import get_catalog_service
from skip_api.main import app

CATALOG = "/api/v1/catalog/templates"


class FakeProvisioner:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.calls: list[str] = []

    async def provision(self, application):
        self.calls.append("provision")
        if self.fail:
            raise ProvisioningError("boom")

    async def deprovision(self, application):
        self.calls.append("deprovision")


@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()


def use_provisioner(provisioner: FakeProvisioner) -> None:
    service = ApplicationService(
        get_catalog_service(), InMemoryApplicationRepository(), provisioner
    )
    app.dependency_overrides[get_application_service] = lambda: service


def test_catalog_lists_charts(client):
    ids = {template["id"] for template in client.get(CATALOG).json()}

    assert {"ai-chat", "wissensassistent", "jupyter-notebook"} <= ids


def test_catalog_resolves_model_options(client):
    schema = client.get(f"{CATALOG}/ai-chat").json()["configuration_schema"]

    assert {"const": "gpt-4.1", "title": "GPT-4.1"} in schema["properties"]["model"]["oneOf"]


def test_plan_with_conditional_capability(client):
    url = f"{CATALOG}/wissensassistent/configuration/plan"
    values = {"llm": "gpt-4.1", "embeddingModel": "bge-m3"}

    assert client.post(url, json={"values": values}).status_code == 422

    s3 = client.post(url, json={"values": {**values, "folder": "docs"}}).json()
    fs = client.post(url, json={"values": {**values, "source": "filesystem"}}).json()

    assert s3["capabilities"]["documents"]["parameters"] == {"prefix": "docs"}
    assert "documents" not in fs["capabilities"]


@pytest.mark.parametrize(("fail", "status"), [(False, "deployed"), (True, "failed")])
def test_application_lifecycle(client, fail, status):
    provisioner = FakeProvisioner(fail)
    use_provisioner(provisioner)

    created = client.post(
        "/api/v1/applications",
        json={"name": "nb", "template_id": "jupyter-notebook"},
    )
    assert created.status_code == 202

    url = f"/api/v1/applications/{created.json()['id']}"
    assert client.get(url).json()["status"] == status

    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404
    assert provisioner.calls == ["provision", "deprovision"]


def test_capabilities(client):
    names = [c["name"] for c in client.get("/api/v1/capabilities").json()]
    llm = client.get("/api/v1/capabilities/llm-inference").json()
    http = client.get("/api/v1/capabilities/http-exposure").json()

    assert names == ["http-exposure", "llm-inference", "postgresql"]
    assert "models" in llm["parameters_schema"]["properties"]
    assert http["parameters_schema"]["required"] == [
        "applicationName", "applicationId", "serviceName", "port"
    ]
    assert client.get("/api/v1/capabilities/nope").status_code == 404


@pytest.mark.parametrize("name", ["My Notebook", "-nb", "nb_1", "x" * 64])
def test_application_name_must_be_dns_label(client, name):
    use_provisioner(FakeProvisioner())

    response = client.post(
        "/api/v1/applications",
        json={"name": name, "template_id": "jupyter-notebook"},
    )

    assert response.status_code == 422


def test_application_name_is_unique(client):
    use_provisioner(FakeProvisioner())
    request = {"name": "nb", "template_id": "jupyter-notebook"}

    assert client.post("/api/v1/applications", json=request).status_code == 202
    assert client.post("/api/v1/applications", json=request).status_code == 409


def test_jupyter_plan_requests_http_exposure(client):
    plan = client.post(
        f"{CATALOG}/jupyter-notebook/configuration/plan", json={"values": {}}
    ).json()

    assert plan["capabilities"] == {
        "web": {"type": "http-exposure", "parameters": {"access": "public"}}
    }


def test_helm_values_carry_application_identity(tmp_path):
    from uuid import uuid4

    from skip_api.applications.models import AppInstance
    from skip_api.applications.provisioner import HelmApplicationProvisioner
    from skip_api.catalog.models import ChartReference, InstantiationPlan

    application = AppInstance(
        id=uuid4(),
        name="nb",
        plan=InstantiationPlan(
            template_id="jupyter-notebook",
            template_version="0.1.0",
            chart=ChartReference(name="jupyter-notebook", version="0.1.0"),
            configuration={},
            capabilities={},
        ),
    )

    values = HelmApplicationProvisioner(tmp_path, "apps")._build_values(application)

    assert values["application"] == {"id": application.id.hex, "name": "nb"}


class FakeClaims:
    def __init__(self):
        self.claims = {}

    async def claims_by_release(self):
        return self.claims


def test_application_shows_url_of_ready_exposure(client):
    from skip_api.applications.claims import ClaimStatus

    claims = FakeClaims()
    service = ApplicationService(
        get_catalog_service(), InMemoryApplicationRepository(), FakeProvisioner(), claims
    )
    app.dependency_overrides[get_application_service] = lambda: service

    created = client.post(
        "/api/v1/applications",
        json={"name": "nb", "template_id": "jupyter-notebook"},
    ).json()
    release = f"app-{created['id'].replace('-', '')}"
    url = f"/api/v1/applications/{created['id']}"

    claims.claims = {
        release: [ClaimStatus(name=f"{release}-web", capability="http-exposure")]
    }
    pending = client.get(url).json()
    assert pending["url"] is None
    assert pending["claims"][0]["phase"] == "Pending"

    claims.claims[release][0].phase = "Ready"
    claims.claims[release][0].outputs = {"url": "http://nb.apps.localhost:8080"}
    assert client.get("/api/v1/applications").json()[0]["url"] == "http://nb.apps.localhost:8080"


def test_claim_reader_groups_by_release(monkeypatch):
    import asyncio

    from skip_api.applications import claims

    items = [
        {
            "metadata": {"name": "app-1-web", "labels": {claims.RELEASE_LABEL: "app-1"}},
            "spec": {"capability": "http-exposure"},
            "status": {"phase": "Ready", "outputs": {"url": "http://x"}},
        },
        {"metadata": {"name": "other"}, "spec": {"capability": "llm-inference"}},
    ]
    reader = claims.KubernetesClaimReader("apps")
    monkeypatch.setattr(reader, "_list", lambda: items)

    result = asyncio.run(reader.claims_by_release())

    assert list(result) == ["app-1"]
    assert result["app-1"][0].outputs == {"url": "http://x"}


def test_claim_reader_tolerates_unreachable_cluster(monkeypatch):
    import asyncio

    from skip_api.applications import claims

    reader = claims.KubernetesClaimReader("apps")

    def fail():
        raise RuntimeError("no cluster")

    monkeypatch.setattr(reader, "_list", fail)

    assert asyncio.run(reader.claims_by_release()) == {}


def test_ai_chat_plan_requests_models_and_exposure(client):
    plan = client.post(
        f"{CATALOG}/ai-chat/configuration/plan",
        json={"values": {"model": "gpt-4.1", "embeddingModel": "bge-m3"}},
    ).json()

    assert plan["capabilities"] == {
        "llm": {"type": "llm-inference", "parameters": {"model": "gpt-4.1"}},
        "embedding": {"type": "llm-inference", "parameters": {"model": "bge-m3"}},
        "web": {"type": "http-exposure", "parameters": {"access": "public"}},
    }


class FakeLiteLLM:
    def __init__(self, models=None, error=None):
        self.models = models or []
        self.error = error
        self.calls = 0

    def list_models(self):
        self.calls += 1
        if self.error:
            raise self.error
        return self.models


def test_litellm_models_filtered_by_mode_and_cached():
    import asyncio

    from skip_api.catalog.models import OptionSource
    from skip_api.catalog.options import LiteLLMModelsProvider

    client = FakeLiteLLM([("bge-m3", "embedding"), ("mistral-small", "chat"), ("x", None)])
    provider = LiteLLMModelsProvider(client)
    chat = OptionSource(provider="llm-gateway", resource="models", filters={"capabilities": ["chat"]})
    anything = OptionSource(provider="llm-gateway", resource="models")

    assert [o.value for o in asyncio.run(provider.get_options(chat))] == ["mistral-small"]
    assert [o.value for o in asyncio.run(provider.get_options(anything))] == ["bge-m3", "mistral-small", "x"]
    assert client.calls == 1


def test_unreachable_gateway_returns_503(client):
    from skip_api.catalog.options import LiteLLMModelsProvider, OptionsResolver
    from skip_api.catalog.service import CatalogService

    real = get_catalog_service()
    broken = CatalogService(
        repository=real.repository,
        validator=real.validator,
        options_resolver=OptionsResolver(
            {"llm-gateway": LiteLLMModelsProvider(FakeLiteLLM(error=ConnectionError("down")))}
        ),
        capability_resolver=real.capability_resolver,
    )
    app.dependency_overrides[get_catalog_service] = lambda: broken

    assert client.get(f"{CATALOG}/ai-chat").status_code == 503
    assert client.get(f"{CATALOG}/jupyter-notebook").status_code == 200
