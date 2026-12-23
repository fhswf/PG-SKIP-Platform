import asyncio
import logging
import os
from dataclasses import dataclass

from ...kubernetes.client import delete_secret, ensure_secret, read_secret_value
from ..models import CapabilityClaimSpec, ClaimContext, ReconcileResult
from .litellm import LiteLLMClient
from .models import LLMInferenceParameters

SECRET_KEY = "api-key"
# Endpoint liegt zusaetzlich im Secret, damit Workloads Endpoint und Key ueber
# dieselbe secretKeyRef beziehen koennen, ohne den Claim-Status zu lesen.
ENDPOINT_KEY = "endpoint"
MANAGED_BY = "skip-platform"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DesiredKey:
    """Soll-Zustand des virtuellen Keys, abgeleitet aus dem Claim."""

    alias: str
    models: tuple[str, ...]
    secret_name: str


def build_key_alias(*, namespace: str, claim_name: str) -> str:
    """LiteLLM-Key-Aliase müssen global eindeutig sein; Namespace + Name reicht dafür."""
    return f"skip-{namespace}-{claim_name}"


def secret_name(context: ClaimContext) -> str:
    return f"{context.name}-credentials"


def desired_key(context: ClaimContext, spec: CapabilityClaimSpec) -> DesiredKey:
    """Leitet den Soll-Zustand aus dem Claim ab; ungültige Parameter werfen ValidationError."""
    parameters = LLMInferenceParameters.model_validate(spec.parameters)

    return DesiredKey(
        alias=build_key_alias(namespace=context.namespace, claim_name=context.name),
        models=tuple(parameters.models),
        secret_name=secret_name(context),
    )


class LLMInferenceProvider:
    """Virtuelle LiteLLM-Keys für CapabilityClaims vom Typ `llm-inference`.

    Das Kubernetes-Secret `<claim>-credentials` ist die lokale Quelle der
    Wahrheit für den rohen Key. LiteLLM und der Kubernetes-Client arbeiten
    synchron und laufen deshalb in einem Thread.
    """

    def __init__(
        self,
        gateway_client: LiteLLMClient,
        public_base_url: str | None = None,
    ) -> None:
        self.litellm = gateway_client
        # Endpunkt für die Workloads; Standard ist die interne Proxy-URL
        self.public_base_url = public_base_url or os.environ.get(
            "LITELLM_PUBLIC_BASE_URL", gateway_client.base_url
        )

    async def reconcile(
        self,
        context: ClaimContext,
        spec: CapabilityClaimSpec,
    ) -> ReconcileResult:

        desired = desired_key(context, spec)

        await asyncio.to_thread(self._reconcile_key, context, desired)

        return ReconcileResult(
            ready=True,
            outputs={
                "endpoint": self.public_base_url,
                "secretName": desired.secret_name,
                "secretKey": SECRET_KEY,
            },
        )

    async def delete(self, context: ClaimContext) -> None:
        await asyncio.to_thread(self._delete_key, context)

    def _reconcile_key(self, context: ClaimContext, desired: DesiredKey) -> None:
        """Stellt sicher, dass:

          1. ein virtueller LiteLLM-Key existiert,
          2. seine erlaubten Modelle zum Claim passen,
          3. der rohe Key mit Endpoint im Secret liegt.
        """
        existing_key = read_secret_value(
            namespace=context.namespace, name=desired.secret_name, key=SECRET_KEY
        )

        # Normalfall: Wir kennen den rohen Key und gleichen nur die Policy ab.
        # Das Secret wird trotzdem geschrieben, damit der Endpoint aktuell ist.
        if existing_key and self._sync_policy(context, desired, existing_key):
            self._store_key(context, desired, existing_key)
            return

        # Kein brauchbarer Key: erster Lauf, Secret verloren oder LiteLLM kennt
        # den Key nicht mehr.
        self.litellm.delete_key_by_alias(key_alias=desired.alias)

        new_key = self.litellm.generate_key(
            key_alias=desired.alias,
            models=list(desired.models),
            metadata={
                "managed-by": MANAGED_BY,
                "kubernetes-namespace": context.namespace,
                "capability-claim": context.name,
            },
        )

        self._store_key(context, desired, new_key)

        logger.info(
            "Created LiteLLM virtual key for %s/%s", context.namespace, context.name
        )

    def _sync_policy(
        self, context: ClaimContext, desired: DesiredKey, existing_key: str
    ) -> bool:
        """Gleicht die Modellliste des bekannten Keys ab; False, wenn LiteLLM ihn nicht mehr kennt."""
        if self.litellm.update_key(
            key=existing_key, key_alias=desired.alias, models=list(desired.models)
        ):
            return True

        logger.warning(
            "Secret exists but LiteLLM lost the key for %s/%s; replacing",
            context.namespace,
            context.name,
        )

        return False

    def _store_key(self, context: ClaimContext, desired: DesiredKey, key: str) -> None:
        ensure_secret(
            namespace=context.namespace,
            name=desired.secret_name,
            data={SECRET_KEY: key, ENDPOINT_KEY: self.public_base_url},
            labels={"platform.skip.io/capability": "llm-inference"},
        )

    def _delete_key(self, context: ClaimContext) -> None:
        self.litellm.delete_key_by_alias(
            key_alias=build_key_alias(namespace=context.namespace, claim_name=context.name)
        )
        delete_secret(namespace=context.namespace, name=secret_name(context))

        logger.info(
            "Deleted LiteLLM virtual key for %s/%s", context.namespace, context.name
        )
