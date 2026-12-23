import asyncio
from urllib.parse import quote

from ...kubernetes.client import delete_secret, ensure_secret
from ..models import CapabilityClaimSpec, ClaimContext, ReconcileResult
from .database import Database, DatabaseClient
from .models import PostgreSQLParameters


def database_name(context: ClaimContext) -> str:
    """Name von Datenbank und Rolle; die UID macht ihn clusterweit eindeutig."""
    return "c_" + context.uid.replace("-", "")


def secret_name(context: ClaimContext) -> str:
    return f"{context.name}-postgresql"


def connection_data(database: Database) -> dict[str, str]:
    uri = (
        f"postgresql://{quote(database.username or '', safe='')}:{quote(database.password or '', safe='')}"
        f"@{database.host}:{database.port}/{database.name}?sslmode=require"
    )

    data = {
        "host": database.host,
        "port": str(database.port),
        "database": database.name,
        "username": database.username or "",
        "password": database.password or "",
        "uri": uri,
    }

    if database.ca_cert:
        data["ca.crt"] = database.ca_cert

    return data


class PostgreSQLProvider:
    """Eigene Datenbank je Claim; Zugangsdaten im Secret `<claim>-postgresql`."""

    def __init__(self, database_client: DatabaseClient):
        self.database = database_client

    async def reconcile(
        self,
        context: ClaimContext,
        spec: CapabilityClaimSpec,
    ) -> ReconcileResult:

        params = PostgreSQLParameters.model_validate(spec.parameters)

        database = await self.database.ensure_database(
            resource_name=self._resource_name(context),
            database=database_name(context),
            extensions=params.extensions,
        )

        if not database.ready:
            return ReconcileResult(ready=False, reason="DatabasePending")

        await asyncio.to_thread(
            ensure_secret,
            namespace=context.namespace,
            name=secret_name(context),
            data=connection_data(database),
            labels={"platform.skip.io/capability": "postgresql"},
        )

        return ReconcileResult(
            ready=True,
            outputs={
                "host": database.host,
                "port": database.port,
                "database": database.name,
                "secretName": secret_name(context),
            },
        )

    async def delete(self, context: ClaimContext) -> None:

        await self.database.delete_database(
            resource_name=self._resource_name(context)
        )
        await asyncio.to_thread(
            delete_secret, namespace=context.namespace, name=secret_name(context)
        )

    @staticmethod
    def _resource_name(context: ClaimContext) -> str:
        return f"claim-{context.uid}"
