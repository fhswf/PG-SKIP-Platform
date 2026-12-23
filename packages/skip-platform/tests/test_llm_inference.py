import asyncio

import pytest
from pydantic import ValidationError

from skip_platform.capabilities.llm_inference import provider as module
from skip_platform.capabilities.llm_inference.provider import (
    LLMInferenceProvider,
    desired_key,
)
from skip_platform.capabilities.models import CapabilityClaimSpec, ClaimContext

CONTEXT = ClaimContext(name="my-llm", namespace="cap-test", uid="0000-uid", generation=1)


def spec(parameters) -> CapabilityClaimSpec:
    return CapabilityClaimSpec(capability="llm-inference", parameters=parameters)


def test_desired_key_from_claim():
    desired = desired_key(CONTEXT, spec({"models": ["mistral-small"]}))

    assert desired.alias == "skip-cap-test-my-llm"
    assert desired.models == ("mistral-small",)
    assert desired.secret_name == "my-llm-credentials"


def test_desired_key_accepts_single_model_from_catalog():
    assert desired_key(CONTEXT, spec({"model": "gpt-4.1"})).models == ("gpt-4.1",)


@pytest.mark.parametrize("models", [None, [], "mistral-small", ["ok", 1]])
def test_desired_key_rejects_invalid_models(models):
    with pytest.raises(ValidationError):
        desired_key(CONTEXT, spec({"models": models}))


class FakeLiteLLM:
    base_url = "http://litellm.test:4000"

    def __init__(self, known: bool = True):
        self.known = known
        self.calls: list[str] = []

    def update_key(self, *, key, key_alias, models):
        self.calls.append("update")
        return self.known

    def delete_key_by_alias(self, *, key_alias):
        self.calls.append("delete")

    def generate_key(self, *, key_alias, models, metadata):
        self.calls.append("generate")
        return "sk-new"


@pytest.fixture(autouse=True)
def no_public_url(monkeypatch):
    monkeypatch.delenv("LITELLM_PUBLIC_BASE_URL", raising=False)


@pytest.fixture
def secrets(monkeypatch):
    store: dict[str, dict] = {}

    monkeypatch.setattr(
        module,
        "read_secret_value",
        lambda *, namespace, name, key: store.get(name, {}).get(key),
    )
    monkeypatch.setattr(
        module,
        "ensure_secret",
        lambda *, namespace, name, data, labels: store.__setitem__(name, dict(data)),
    )
    monkeypatch.setattr(
        module, "delete_secret", lambda *, namespace, name: store.pop(name, None)
    )

    return store


@pytest.mark.parametrize(
    ("existing", "known", "calls", "key"),
    [
        (None, True, ["delete", "generate"], "sk-new"),
        ("sk-old", True, ["update"], "sk-old"),
        ("sk-old", False, ["update", "delete", "generate"], "sk-new"),
    ],
)
def test_reconcile(secrets, existing, known, calls, key):
    if existing:
        secrets["my-llm-credentials"] = {"api-key": existing}

    litellm = FakeLiteLLM(known)
    provider = LLMInferenceProvider(gateway_client=litellm)  # type: ignore[arg-type]

    result = asyncio.run(provider.reconcile(CONTEXT, spec({"models": ["m"]})))

    assert result.ready
    assert result.outputs == {
        "endpoint": "http://litellm.test:4000",
        "secretName": "my-llm-credentials",
        "secretKey": "api-key",
    }
    assert litellm.calls == calls
    assert secrets["my-llm-credentials"] == {
        "api-key": key,
        "endpoint": "http://litellm.test:4000",
    }


def test_delete_removes_key_and_secret(secrets):
    secrets["my-llm-credentials"] = {"api-key": "sk"}
    litellm = FakeLiteLLM()

    asyncio.run(LLMInferenceProvider(gateway_client=litellm).delete(CONTEXT))  # type: ignore[arg-type]

    assert litellm.calls == ["delete"]
    assert secrets == {}


def test_list_models_deduplicates_deployments(monkeypatch):
    from skip_platform.capabilities.llm_inference.litellm import LiteLLMClient

    class Response:
        status_code = 200
        text = ""

        def raise_for_status(self):
            pass

        def json(self):
            return {
                "data": [
                    {"model_name": "mistral-small", "model_info": {"mode": "chat"}},
                    {"model_name": "mistral-small", "model_info": {"mode": "chat"}},
                    {"model_name": "bge-m3", "model_info": {"mode": "embedding"}},
                    {"model_name": "custom", "model_info": None},
                ]
            }

    client = LiteLLMClient("http://litellm", "sk-master")
    monkeypatch.setattr(client.session, "get", lambda url, **kwargs: Response())

    assert client.list_models() == [
        ("bge-m3", "embedding"),
        ("custom", None),
        ("mistral-small", "chat"),
    ]
