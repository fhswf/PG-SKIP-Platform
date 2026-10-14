import os

import kopf

from capabilities import (
    Capability,
    Claim,
    InvalidClaimError,
    TransientError,
    ready_condition,
)
from capabilities.authentik import (
    CAPABILITY_TYPE as IDENTITY,
    AuthentikCapability,
)
from capabilities.litellm import CAPABILITY_TYPE as LITELLM, LiteLLMCapability

GROUP = os.environ.get("API_GROUP", "platform.skip.io")
VERSION = os.environ.get("API_VERSION", "v1alpha1")
PLURAL = "capabilityclaims"

RETRY_DELAY_SECONDS = 10


# Registry der unterstützten Capabilities, Schlüssel ist `spec.type` des Claims.
capabilities: dict[str, Capability] = {
    LITELLM: LiteLLMCapability(),
    IDENTITY: AuthentikCapability(),
}


def set_ready(patch: kopf.Patch, *, status: str, reason: str, message: str) -> None:
    patch.status["conditions"] = [
        ready_condition(status=status, reason=reason, message=message[:1000])
    ]


@kopf.on.create(GROUP, VERSION, PLURAL)
@kopf.on.update(GROUP, VERSION, PLURAL)
@kopf.on.resume(GROUP, VERSION, PLURAL)
def reconcile_capability_claim(
    body: kopf.Body,
    namespace: str | None,
    patch: kopf.Patch,
    **_,
):
    if namespace is None:
        return

    claim = Claim.from_body(body)
    capability = capabilities.get(claim.type)

    if capability is None:
        # Unbekannter Typ: sichtbar im Status melden und nicht erneut versuchen.
        set_ready(
            patch,
            status="False",
            reason="UnsupportedCapability",
            message=f"unknown capability type {claim.type!r}",
        )
        raise kopf.PermanentError(f"unsupported capability type {claim.type!r}")

    try:
        binding = capability.provision(claim)
    except InvalidClaimError as exc:
        set_ready(patch, status="False", reason="InvalidClaim", message=str(exc))
        raise kopf.PermanentError(str(exc)) from exc
    except TransientError as exc:
        set_ready(patch, status="False", reason="ProvisioningFailed", message=str(exc))
        raise kopf.TemporaryError(str(exc), delay=RETRY_DELAY_SECONDS) from exc

    patch.status["binding"] = binding.to_status()
    set_ready(
        patch,
        status="True",
        reason="Provisioned",
        message=f"{claim.type} capability is ready",
    )


@kopf.on.delete(GROUP, VERSION, PLURAL)
def cleanup_capability_claim(body: kopf.Body, namespace: str | None, **_):
    if namespace is None:
        return

    claim = Claim.from_body(body)
    capability = capabilities.get(claim.type)

    if capability is None:
        return

    try:
        capability.cleanup(claim)
    except TransientError as exc:
        # Kopf behält seinen Finalizer und versucht das Löschen erneut.
        raise kopf.TemporaryError(str(exc), delay=RETRY_DELAY_SECONDS) from exc
