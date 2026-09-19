from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Mapping, Protocol

import kopf


# ---------------------------------------------------------------------------
# Fehler, die eine Capability an den Operator meldet
# ---------------------------------------------------------------------------


class CapabilityError(Exception):
    """Basisklasse für Fehler, die eine Capability beim Bereitstellen meldet."""


class TransientError(CapabilityError):
    """Vorübergehender Fehler; der Operator versucht es später erneut."""


class InvalidClaimError(CapabilityError):
    """Der Claim ist ungültig; ohne Änderung am Claim ist ein Retry sinnlos."""


# ---------------------------------------------------------------------------
# Datenobjekte zwischen Operator und Capability
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Claim:
    """Der für eine Capability relevante Ausschnitt eines CapabilityClaim."""

    name: str
    namespace: str
    uid: str
    api_version: str
    kind: str
    spec: Mapping[str, Any]

    @classmethod
    def from_body(cls, body: kopf.Body) -> "Claim":
        meta = body["metadata"]

        return cls(
            name=meta["name"],
            namespace=meta["namespace"],
            uid=meta["uid"],
            api_version=body["apiVersion"],
            kind=body["kind"],
            spec=body.get("spec") or {},
        )

    @property
    def type(self) -> str:
        return self.spec.get("type", "")

    @property
    def properties(self) -> Mapping[str, Any]:
        return self.spec.get("properties") or {}


@dataclass(frozen=True)
class SecretRef:
    name: str
    key: str


@dataclass(frozen=True)
class Binding:
    """Verbindungsdaten, die der Operator nach `.status.binding` schreibt."""

    endpoint: str
    secret_ref: SecretRef

    def to_status(self) -> dict[str, Any]:
        return {
            "endpoint": self.endpoint,
            "secretRef": {"name": self.secret_ref.name, "key": self.secret_ref.key},
        }


# ---------------------------------------------------------------------------
# Capability-Interface
# ---------------------------------------------------------------------------


class Capability(Protocol):
    """Ein Plattform-Service, der für einen CapabilityClaim bereitgestellt werden kann.

    `provision` muss idempotent sein: Es wird bei create, update und resume
    aufgerufen und soll aus dem beobachteten Zustand den gewünschten
    herstellen, egal welches Ereignis den Aufruf ausgelöst hat.
    """

    def provision(self, claim: Claim) -> Binding:
        """Bringt den externen Service in Einklang mit dem Claim.

        Wirft `InvalidClaimError` bei ungültigem Spec und `TransientError`,
        wenn der Versuch später wiederholt werden soll.
        """
        ...

    def cleanup(self, claim: Claim) -> None:
        """Gibt externe Ressourcen frei, wenn der Claim gelöscht wird."""
        ...


def ready_condition(*, status: str, reason: str, message: str = "") -> dict[str, str]:
    """Erzeugt eine Ready-Condition mit allen Pflichtfeldern der CRD."""
    return {
        "type": "Ready",
        "status": status,
        "reason": reason,
        "message": message,
        "lastTransitionTime": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


__all__ = [
    "Binding",
    "Capability",
    "CapabilityError",
    "Claim",
    "InvalidClaimError",
    "SecretRef",
    "TransientError",
    "ready_condition",
]
