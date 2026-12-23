from typing import Protocol

from .models import (
    CapabilityClaimSpec,
    ClaimContext,
    ReconcileResult,
)


class CapabilityProvider(Protocol):
    """Bringt den Plattform-Service in Einklang mit einem CapabilityClaim.

    `reconcile` ist idempotent. Ungültige Parameter melden Provider mit einem
    `pydantic.ValidationError`, alle anderen Exceptions gelten als
    vorübergehend.
    """

    async def reconcile(
        self,
        context: ClaimContext,
        spec: CapabilityClaimSpec,
    ) -> ReconcileResult: ...

    async def delete(
        self,
        context: ClaimContext,
    ) -> None: ...
