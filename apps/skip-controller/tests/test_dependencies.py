import pytest

from skip_controller.dependencies import CAPABILITIES, create_registry, enabled_types
from skip_platform.capabilities.http_exposure.provider import HTTPExposureProvider
from skip_platform.capabilities.postgresql.provider import PostgreSQLProvider


def provided(registry) -> list[str]:
    names = []
    for definition in registry.list_definitions():
        try:
            registry.get_provider(definition.name)
        except KeyError:
            continue
        names.append(definition.name)
    return names


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("HTTP_EXPOSURE_BASE_DOMAIN", "skip.example")
    monkeypatch.setenv("LITELLM_MASTER_KEY", "sk-master")
    return monkeypatch


def test_all_providers_when_configured(env):
    registry = create_registry()

    assert provided(registry) == ["http-exposure", "llm-inference", "postgresql"]
    assert isinstance(registry.get_provider("http-exposure"), HTTPExposureProvider)
    assert registry.get_provider("http-exposure").base_domain == "skip.example"
    assert isinstance(registry.get_provider("postgresql"), PostgreSQLProvider)


def test_enabled_filter_keeps_all_definitions(env):
    registry = create_registry(enabled={"postgresql"})

    assert len(registry.list_definitions()) == len(CAPABILITIES)
    assert provided(registry) == ["postgresql"]


def test_missing_config_leaves_capability_without_provider(env):
    env.delenv("HTTP_EXPOSURE_BASE_DOMAIN")
    env.delenv("LITELLM_MASTER_KEY")

    assert provided(create_registry()) == ["postgresql"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(None, None), ("", None), (" llm-inference , foo,", {"llm-inference", "foo"})],
)
def test_enabled_types_from_env(monkeypatch, raw, expected):
    if raw is None:
        monkeypatch.delenv("CAPABILITY_TYPES", raising=False)
    else:
        monkeypatch.setenv("CAPABILITY_TYPES", raw)

    assert enabled_types() == expected


def test_http_exposure_public_port(env):
    env.setenv("HTTP_EXPOSURE_PORT", "8080")

    assert create_registry().get_provider("http-exposure").public_port == 8080
