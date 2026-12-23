from typing import Protocol

from pydantic import BaseModel


class Route(BaseModel):
    name: str
    hostname: str
    # True, sobald das Gateway die Route ausliefert
    ready: bool


class GatewayClient(Protocol):

    async def ensure_route(
        self,
        *,
        name: str,
        namespace: str,
        hostname: str,
        service_name: str,
        service_port: int,
        access: str,
        application_id: str,
    ) -> Route: ...

    async def delete_route(self, *, name: str, namespace: str) -> None: ...
