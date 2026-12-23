from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from ..catalog.models import InstantiationPlan
from .claims import ClaimStatus


class ApplicationStatus(StrEnum):
    PENDING = "pending"
    PROVISIONING = "provisioning"
    DEPLOYED = "deployed"
    RUNNING = "running"
    FAILED = "failed"


class AppInstance(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    name: str

    plan: InstantiationPlan

    status: ApplicationStatus = ApplicationStatus.PENDING
    error: str | None = None


def release_name(application: "AppInstance") -> str:
    return f"app-{application.id.hex}"


class ApplicationView(AppInstance):
    """App mit dem Zustand ihrer Claims aus dem Cluster."""

    claims: list[ClaimStatus] = Field(default_factory=list)
    # Aus einem bereiten http-exposure-Claim
    url: str | None = None
