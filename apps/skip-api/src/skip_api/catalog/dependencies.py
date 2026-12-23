import os
from functools import lru_cache
from pathlib import Path

from skip_platform.capabilities.llm_inference.litellm import LiteLLMClient

from .bindings import CapabilityResolver
from .repository import LocalTemplateRepository
from .service import CatalogService
from .validator import ConfigurationValidator
from .options import LiteLLMModelsProvider, MockLLMGatewayProvider, OptionsProvider, OptionsResolver

# services/skip-api/charts, unabhaengig vom Arbeitsverzeichnis
DEFAULT_CHARTS_DIR = Path(__file__).resolve().parents[3] / "charts"


# litellm (Standard): Modelle aus LITELLM_BASE_URL mit LITELLM_MASTER_KEY;
# mock: feste Beispielmodelle fuer Tests und Entwicklung ohne Cluster
MODEL_SOURCE_ENV = "MODEL_SOURCE"


def llm_gateway_provider() -> OptionsProvider:
    source = os.environ.get(MODEL_SOURCE_ENV, "litellm")

    if source == "mock":
        return MockLLMGatewayProvider()

    if source == "litellm":
        return LiteLLMModelsProvider(LiteLLMClient.from_env())

    raise ValueError(f"Unknown {MODEL_SOURCE_ENV}: {source}")


@lru_cache(maxsize=1)
def get_catalog_service() -> CatalogService:

    options_resolver = OptionsResolver(
        providers={
            "llm-gateway": llm_gateway_provider(),
        }
    )

    return CatalogService(
        repository=LocalTemplateRepository(
            directory=DEFAULT_CHARTS_DIR,
        ),
        validator=ConfigurationValidator(),
        options_resolver=options_resolver,
        capability_resolver=CapabilityResolver()
    )
