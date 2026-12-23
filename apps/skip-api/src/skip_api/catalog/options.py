import asyncio
import logging
import time
from copy import deepcopy
from typing import Protocol

from skip_platform.capabilities.llm_inference.litellm import LiteLLMClient

from .models import Option, OptionSource

logger = logging.getLogger(__name__)


class OptionsUnavailableError(RuntimeError):
    """Die Quelle einer Auswahlliste ist nicht erreichbar."""


class OptionsProvider(Protocol):

    async def get_options(
        self,
        source: OptionSource,
    ) -> list[Option]: ...


class MockLLMGatewayProvider:

    MODELS = [
        ("gpt-4.1", "GPT-4.1", {"chat"}),
        ("llama-3.3-70b", "Llama 3.3 70B", {"chat"}),
        ("qwen2.5-72b", "Qwen 2.5 72B", {"chat"}),
        ("mistral-embed", "Mistral Embed", {"embedding"}),
        ("bge-m3", "BGE-M3", {"embedding"}),
    ]

    async def get_options(
        self,
        source: OptionSource,
    ) -> list[Option]:

        if source.resource != "models":
            raise ValueError("Unsupported resource")

        wanted = set(source.filters.get("capabilities", []))

        return [
            Option(value=value, label=label)
            for value, label, capabilities in self.MODELS
            if wanted <= capabilities
        ]


class LiteLLMModelsProvider:
    """Modelle aus LiteLLM; `filters.capabilities` prueft den Modus (chat, embedding).

    Die Liste wird kurz zwischengespeichert, weil jedes Formular und jede
    Validierung sie braucht.
    """

    def __init__(self, client: LiteLLMClient, ttl_seconds: float = 30):
        self.client = client
        self.ttl_seconds = ttl_seconds
        self._cached: list[tuple[str, str | None]] | None = None
        self._cached_at = 0.0

    async def get_options(
        self,
        source: OptionSource,
    ) -> list[Option]:

        if source.resource != "models":
            raise ValueError("Unsupported resource")

        wanted = set(source.filters.get("capabilities", []))

        return [
            Option(value=name, label=name)
            for name, mode in await self._models()
            if wanted <= {mode}
        ]

    async def _models(self) -> list[tuple[str, str | None]]:
        if self._cached is not None and time.monotonic() - self._cached_at < self.ttl_seconds:
            return self._cached

        try:
            models = await asyncio.to_thread(self.client.list_models)
        except Exception as error:
            logger.warning("Could not load models from LiteLLM: %s", error)
            raise OptionsUnavailableError("LLM gateway is not reachable") from error

        self._cached, self._cached_at = models, time.monotonic()

        return models


class OptionsResolver:

    def __init__(
        self,
        providers: dict[str, OptionsProvider],
    ):
        self.providers = providers

    async def resolve(self, schema: dict) -> dict:

        resolved = deepcopy(schema)

        for field in resolved.get("properties", {}).values():

            source_data = field.pop("x-platform-source", None)

            if source_data is None:
                continue

            source = OptionSource.model_validate(source_data)

            provider = self.providers.get(source.provider)

            if provider is None:
                raise ValueError(
                    f"Unknown provider: {source.provider}"
                )

            options = await provider.get_options(source)

            if options:
                field["oneOf"] = [
                    {
                        "const": option.value,
                        "title": option.label,
                    }
                    for option in options
                ]
            else:
                field["not"] = {}

        return resolved
