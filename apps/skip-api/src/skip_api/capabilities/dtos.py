from typing import Any

from pydantic import BaseModel


class CapabilityDto(BaseModel):
    name: str
    description: str
    # JSON Schema von `spec.parameters` eines Claims dieser Capability
    parameters_schema: dict[str, Any]
