import asyncio
import logging
from typing import Any, Protocol

from pydantic import BaseModel, Field
from skip_platform.kubernetes.client import custom_objects

logger = logging.getLogger(__name__)

GROUP = "platform.skip.io"
VERSION = "v1alpha1"
PLURAL = "capabilityclaims"
# Helm setzt das Label auf den Release-Namen (app-<id>), siehe provisioner.py
RELEASE_LABEL = "app.kubernetes.io/instance"


class ClaimStatus(BaseModel):
    """Zustand eines CapabilityClaims, wie ihn der skip-controller meldet."""

    name: str
    capability: str
    phase: str = "Pending"
    message: str | None = None
    outputs: dict[str, Any] = Field(default_factory=dict)


class ClaimReader(Protocol):

    async def claims_by_release(self) -> dict[str, list[ClaimStatus]]: ...


class NoClaimReader(ClaimReader):

    async def claims_by_release(self) -> dict[str, list[ClaimStatus]]:
        return {}


def claim_status(claim: dict[str, Any]) -> ClaimStatus:
    status = claim.get("status") or {}

    return ClaimStatus(
        name=claim["metadata"]["name"],
        capability=claim.get("spec", {}).get("capability", ""),
        phase=status.get("phase") or "Pending",
        message=status.get("message"),
        outputs=status.get("outputs") or {},
    )


class KubernetesClaimReader(ClaimReader):
    """Liest alle Claims der Apps mit einem Aufruf je Anfrage."""

    def __init__(self, namespace: str):
        self.namespace = namespace

    async def claims_by_release(self) -> dict[str, list[ClaimStatus]]:
        try:
            claims = await asyncio.to_thread(self._list)
        except Exception as error:  # Cluster nicht erreichbar: Apps trotzdem listen
            logger.warning("Could not read capability claims: %s", error)
            return {}

        result: dict[str, list[ClaimStatus]] = {}

        for claim in claims:
            release = (claim["metadata"].get("labels") or {}).get(RELEASE_LABEL)
            if release:
                result.setdefault(release, []).append(claim_status(claim))

        return result

    def _list(self) -> list[dict[str, Any]]:
        response = custom_objects().list_namespaced_custom_object(
            GROUP,
            VERSION,
            self.namespace,
            PLURAL,
            label_selector=RELEASE_LABEL,
        )

        return response.get("items", [])
