import os

import kopf
from pydantic import ValidationError

from skip_platform.capabilities.models import (
    CapabilityClaimSpec,
    ClaimContext,
)

from .dependencies import get_registry

GROUP = os.environ.get("API_GROUP", "platform.skip.io")
VERSION = os.environ.get("API_VERSION", "v1alpha1")
PLURAL = "capabilityclaims"

RETRY_DELAY_SECONDS = 10


def claim_context(meta) -> ClaimContext:
    return ClaimContext(
        name=meta["name"],
        namespace=meta["namespace"],
        uid=meta["uid"],
        generation=meta.get("generation", 1),
    )


def failure_message(spec, error: ValidationError | KeyError) -> str:
    """Kurze, lesbare Ursache fuer `status.message`."""
    if isinstance(error, KeyError):
        capability = spec.get("capability")
        return f"Capability {capability!r} is unknown or has no provider"

    details = "; ".join(
        f"{'.'.join(map(str, e['loc'])) or 'spec'}: {e['msg']}" for e in error.errors()
    )
    return f"Invalid claim: {details}"


@kopf.on.startup()
async def create_providers(logger: kopf.Logger, **_):
    # Provider einmal beim Start anlegen, damit Konfigurationsfehler sofort im Log stehen
    registry = get_registry()
    served = []

    for definition in registry.list_definitions():
        try:
            registry.get_provider(definition.name)
        except KeyError:
            continue

        served.append(definition.name)

    logger.info("Serving capabilities: %s", ", ".join(served) or "none")


@kopf.on.create(GROUP, VERSION, PLURAL)
@kopf.on.update(GROUP, VERSION, PLURAL, field="spec")
@kopf.on.resume(GROUP, VERSION, PLURAL)
async def reconcile_claim(
    spec,
    meta,
    patch,
    **kwargs,
):
    registry = get_registry()

    try:
        claim = CapabilityClaimSpec.model_validate(spec)

        definition = registry.get_definition(
            claim.capability
        )

        definition.parameters_model.model_validate(
            claim.parameters
        )

        provider = registry.get_provider(
            claim.capability
        )

    except (ValidationError, KeyError) as error:
        message = failure_message(spec, error)

        patch.status["phase"] = "Failed"
        patch.status["message"] = message
        raise kopf.PermanentError(message) from error

    context = claim_context(meta)

    result = await provider.reconcile(context, claim)

    patch.status["phase"] = (
        "Ready" if result.ready else "Pending"
    )

    patch.status["observedGeneration"] = context.generation
    patch.status["outputs"] = result.outputs if result.ready else None
    # null entfernt eine alte Meldung, sobald der Claim bereit ist
    patch.status["message"] = (
        None if result.ready else result.reason or "Capability not ready"
    )

    if not result.ready:
        raise kopf.TemporaryError(
            patch.status["message"],
            delay=RETRY_DELAY_SECONDS,
        )


@kopf.on.delete(GROUP, VERSION, PLURAL)
async def delete_claim(spec, meta, **kwargs):

    context = claim_context(meta)

    # Ohne Provider wurde nichts angelegt. Ein KeyError hier wuerde den
    # Finalizer halten und das Loeschen des Claims endlos blockieren.
    try:
        provider = get_registry().get_provider(
            spec["capability"]
        )
    except KeyError:
        return

    await provider.delete(context)
