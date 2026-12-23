from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CapabilityClaimSpec(BaseModel):
    """`spec` eines CapabilityClaims."""

    capability: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class ClaimContext(BaseModel):
    """Identität des Claims, für den ein Provider arbeitet."""

    name: str
    namespace: str
    uid: str
    generation: int


class ReconcileResult(BaseModel):
    """Ergebnis eines Reconcile-Laufs; `outputs` landet in `.status.outputs`."""

    ready: bool
    # Grund fuer ready=False; der Controller meldet ihn beim Retry
    reason: str | None = None

    outputs: dict[str, Any] = Field(default_factory=dict)


class CapabilityParameters(BaseModel):
    """Basis der Parameter einer Capability (`spec.parameters`)."""

    model_config = ConfigDict(extra="forbid")


class CapabilityDefinition(BaseModel):
    """Beschreibt einen Capability-Typ; der Provider wird getrennt registriert."""

    name: str
    description: str

    parameters_model: type[BaseModel]
