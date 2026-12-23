from .models import CapabilityDefinition
from .provider import CapabilityProvider


class CapabilityRegistry:

    def __init__(self):
        self._definitions: dict[str, CapabilityDefinition] = {}
        self._providers: dict[str, CapabilityProvider] = {}

    def register(
        self,
        definition: CapabilityDefinition,
        provider: CapabilityProvider | None = None,
    ) -> None:

        self._definitions[definition.name] = definition

        if provider is not None:
            self._providers[definition.name] = provider

    def get_definition(
        self,
        name: str,
    ) -> CapabilityDefinition:

        return self._definitions[name]

    def get_provider(self, name: str) -> CapabilityProvider:

        return self._providers[name]

    def list_definitions(self) -> list[CapabilityDefinition]:

        return list(self._definitions.values())
