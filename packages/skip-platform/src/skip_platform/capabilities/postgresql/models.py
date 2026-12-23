from typing import Annotated

from pydantic import Field

from ..models import CapabilityDefinition, CapabilityParameters


class PostgreSQLParameters(CapabilityParameters):
    """Eigene Datenbank mit gleichnamiger Rolle auf dem Plattform-PostgreSQL.

    Den Namen vergibt der Provider aus der UID des Claims, damit kein Claim
    eine fremde Datenbank übernehmen kann.
    """

    extensions: list[Annotated[str, Field(pattern=r"^[a-z_][a-z0-9_]*$")]] = Field(
        default_factory=list
    )


POSTGRESQL = CapabilityDefinition(
    name="postgresql",
    description="Eigene PostgreSQL-Datenbank mit Rolle",
    parameters_model=PostgreSQLParameters,
)
