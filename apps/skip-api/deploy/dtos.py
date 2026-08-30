from typing import Any

from pydantic import BaseModel, Field


class DeployRequest(BaseModel):
    template: str
    name: str
    namespace: str
    values: dict[str, Any] = Field(default_factory=dict)


class Deployment(BaseModel):
    template: str
    namespace: str
    name: str
    phase: str | None = None
    message: str | None = None
    status: dict[str, Any] = Field(default_factory=dict)
