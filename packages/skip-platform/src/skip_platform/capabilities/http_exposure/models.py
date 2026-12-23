from typing import Literal

from pydantic import Field

from ..models import CapabilityDefinition, CapabilityParameters


class HTTPExposureParameters(CapabilityParameters):
    """Macht einen Service im Namespace des Claims unter `<applicationName>.apps.<domain>` erreichbar."""

    applicationName: str = Field(pattern=r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
    applicationId: str = Field(min_length=1, max_length=63)
    serviceName: str = Field(min_length=1)
    port: int = Field(ge=1, le=65535)
    # Vorerst nur oeffentlich; geschuetzter Zugang folgt mit dem Auth-Design
    access: Literal["public"] = "public"


HTTP_EXPOSURE = CapabilityDefinition(
    name="http-exposure",
    description="Erreichbarkeit eines Services über HTTP(S)",
    parameters_model=HTTPExposureParameters,
)
