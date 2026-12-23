from skip_platform.capabilities.http_exposure.models import HTTP_EXPOSURE
from skip_platform.capabilities.llm_inference.models import LLM_INFERENCE
from skip_platform.capabilities.postgresql.models import POSTGRESQL
from skip_platform.capabilities.registry import CapabilityRegistry

# Nur Definitionen; die Provider laufen im skip-controller
registry = CapabilityRegistry()

registry.register(HTTP_EXPOSURE)
registry.register(LLM_INFERENCE)
registry.register(POSTGRESQL)


def get_capability_registry() -> CapabilityRegistry:
    return registry
