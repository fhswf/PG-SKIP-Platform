import asyncio
from pathlib import Path

import kopf
import pytest
import yaml

from skip_controller import handlers
from skip_platform.capabilities.http_exposure.models import HTTP_EXPOSURE
from skip_platform.capabilities.llm_inference.models import LLM_INFERENCE
from skip_platform.capabilities.models import ReconcileResult
from skip_platform.capabilities.postgresql.models import POSTGRESQL
from skip_platform.capabilities.registry import CapabilityRegistry

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def claim(capability: str | None, parameters: dict) -> kopf.Body:
    spec = {"parameters": parameters}
    if capability is not None:
        spec["capability"] = capability

    return kopf.Body({
        "apiVersion": "platform.skip.io/v1alpha1",
        "kind": "CapabilityClaim",
        "metadata": {"name": "c", "namespace": "ns", "uid": "0000-uid", "generation": 3},
        "spec": spec,
    })


class FakeProvider:
    def __init__(self, result: ReconcileResult | None = None):
        self.result = result
        self.deleted = []

    async def reconcile(self, context, spec):
        return self.result

    async def delete(self, context):
        self.deleted.append(context.uid)


@pytest.fixture
def use_registry(monkeypatch):
    def use(provider=None) -> CapabilityRegistry:
        registry = CapabilityRegistry()
        registry.register(POSTGRESQL, provider)
        registry.register(LLM_INFERENCE)
        monkeypatch.setattr(handlers, "get_registry", lambda: registry)
        return registry

    return use


def reconcile(body: kopf.Body) -> tuple[kopf.Patch, Exception | None]:
    patch = kopf.Patch()

    try:
        asyncio.run(handlers.reconcile_claim(spec=body.spec, meta=body.meta, patch=patch))
    except Exception as exc:
        return patch, exc

    return patch, None


@pytest.mark.parametrize(
    ("file", "definition"),
    [
        ("llm-inference-claim.yaml", LLM_INFERENCE),
        ("http-exposure-claim.yaml", HTTP_EXPOSURE),
        ("postgresql-claim.yaml", POSTGRESQL),
    ],
)
def test_examples_are_valid(file, definition):
    spec = yaml.safe_load((EXAMPLES / file).read_text())["spec"]

    assert spec["capability"] == definition.name
    definition.parameters_model.model_validate(spec["parameters"])


def test_ready(use_registry):
    use_registry(FakeProvider(ReconcileResult(ready=True, outputs={"url": "http://x"})))

    patch, error = reconcile(claim("postgresql", {}))

    assert error is None
    assert patch.status == {
        "phase": "Ready",
        "observedGeneration": 3,
        "outputs": {"url": "http://x"},
        "message": None,
    }


def test_pending(use_registry):
    use_registry(FakeProvider(ReconcileResult(ready=False, reason="DatabasePending")))

    patch, error = reconcile(claim("postgresql", {}))

    assert isinstance(error, kopf.TemporaryError)
    assert "DatabasePending" in str(error)
    assert patch.status == {
        "phase": "Pending",
        "observedGeneration": 3,
        "outputs": None,
        "message": "DatabasePending",
    }


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (claim(None, {}), "Invalid claim: capability: Field required"),
        (claim("unknown", {}), "Capability 'unknown' is unknown or has no provider"),
        (
            claim("postgresql", {"extensions": ["a b"]}),
            "Invalid claim: extensions.0: String should match pattern '^[a-z_][a-z0-9_]*$'",
        ),
        (claim("llm-inference", {"models": ["m"]}), "Capability 'llm-inference' is unknown or has no provider"),
    ],
)
def test_failed(use_registry, body, message):
    use_registry(FakeProvider())

    patch, error = reconcile(body)

    assert isinstance(error, kopf.PermanentError)
    assert str(error) == message
    assert patch.status == {"phase": "Failed", "message": message}


def test_delete(use_registry):
    provider = FakeProvider()
    use_registry(provider)

    for body in (claim("postgresql", {}), claim("llm-inference", {}), claim(None, {})):
        asyncio.run(handlers.delete_claim(spec=body.spec, meta=body.meta))

    assert provider.deleted == ["0000-uid"]
