import logging
import os
from functools import lru_cache
from typing import Callable

from skip_platform.capabilities.http_exposure.models import HTTP_EXPOSURE
from skip_platform.capabilities.http_exposure.provider import HTTPExposureProvider
from skip_platform.capabilities.llm_inference.litellm import LiteLLMClient
from skip_platform.capabilities.llm_inference.models import LLM_INFERENCE
from skip_platform.capabilities.llm_inference.provider import LLMInferenceProvider
from skip_platform.capabilities.models import CapabilityDefinition
from skip_platform.capabilities.postgresql.models import POSTGRESQL
from skip_platform.capabilities.postgresql.provider import PostgreSQLProvider
from skip_platform.capabilities.provider import CapabilityProvider
from skip_platform.capabilities.registry import CapabilityRegistry
from skip_platform.kubernetes.cloudnative_pg import CloudNativePGClient
from skip_platform.kubernetes.ingress import IngressGatewayClient

ENABLED_TYPES_ENV = "CAPABILITY_TYPES"

logger = logging.getLogger(__name__)


def enabled_types() -> set[str] | None:
    """Liest CAPABILITY_TYPES (kommagetrennt); None bedeutet: alle."""
    raw = os.environ.get(ENABLED_TYPES_ENV, "").strip()

    if not raw:
        return None

    return {name.strip() for name in raw.split(",") if name.strip()}


def required_env(name: str) -> str:
    value = os.environ.get(name)

    if not value:
        raise RuntimeError(f"{name} is not set")

    return value


def http_exposure_provider() -> CapabilityProvider:
    gateway_client = IngressGatewayClient(
        ingress_class=os.environ.get("HTTP_EXPOSURE_INGRESS_CLASS") or None,
    )

    port = os.environ.get("HTTP_EXPOSURE_PORT", "").strip()

    return HTTPExposureProvider(
        gateway_client=gateway_client,
        base_domain=required_env("HTTP_EXPOSURE_BASE_DOMAIN"),
        scheme=os.environ.get("HTTP_EXPOSURE_SCHEME", "https"),
        public_port=int(port) if port else None,
    )


def llm_inference_provider() -> CapabilityProvider:
    llm_gateway_client = LiteLLMClient.from_env()

    return LLMInferenceProvider(
        gateway_client=llm_gateway_client,
    )


def postgresql_provider() -> CapabilityProvider:
    database_client = CloudNativePGClient(
        cluster=os.environ.get("POSTGRESQL_CLUSTER", "platform-postgres"),
        namespace=os.environ.get("POSTGRESQL_NAMESPACE", "db"),
    )

    return PostgreSQLProvider(
        database_client=database_client,
    )


CAPABILITIES: list[tuple[CapabilityDefinition, Callable[[], CapabilityProvider]]] = [
    (HTTP_EXPOSURE, http_exposure_provider),
    (LLM_INFERENCE, llm_inference_provider),
    (POSTGRESQL, postgresql_provider),
]


def create_registry(
    enabled: set[str] | None = None,
    capabilities: list[tuple[CapabilityDefinition, Callable[[], CapabilityProvider]]] = CAPABILITIES,
) -> CapabilityRegistry:
    """Alle Definitionen; Provider nur für aktivierte Capabilities.

    Fehlt einem Provider Konfiguration, bleibt die Capability ohne Provider,
    statt den Controller zu blockieren; ihre Claims landen in `Failed`.
    """
    registry = CapabilityRegistry()

    for definition, create_provider in capabilities:
        provider = None

        if enabled is not None and definition.name not in enabled:
            logger.info("Capability %r is not enabled", definition.name)
        else:
            try:
                provider = create_provider()
            except Exception:
                logger.exception("Cannot create provider for %r", definition.name)

        registry.register(definition=definition, provider=provider)

    return registry


@lru_cache(maxsize=1)
def get_registry() -> CapabilityRegistry:
    return create_registry(enabled_types())
