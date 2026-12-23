from typing import Protocol

from pydantic import BaseModel


class Database(BaseModel):
    name: str
    host: str
    port: int
    # True, sobald Rolle, Datenbank und Zugangsdaten existieren
    ready: bool

    username: str | None = None
    password: str | None = None
    ca_cert: str | None = None


class DatabaseClient(Protocol):

    async def ensure_database(
        self,
        *,
        resource_name: str,
        database: str,
        extensions: list[str],
    ) -> Database: ...

    async def delete_database(self, *, resource_name: str) -> None: ...
