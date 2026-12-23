from typing import Protocol
from uuid import UUID

from .models import AppInstance


class ApplicationRepository(Protocol):

    async def save(self, application: AppInstance) -> None: ...

    async def list(self) -> list[AppInstance]: ...

    async def get(self, application_id: UUID) -> AppInstance | None: ...

    async def delete(self, application_id: UUID) -> None: ...


class InMemoryApplicationRepository(ApplicationRepository):

    def __init__(self) -> None:
        self._applications: dict[UUID, AppInstance] = {}

    async def save(self, application: AppInstance) -> None:
        self._applications[application.id] = application

    async def list(self) -> list[AppInstance]:
        return list(self._applications.values())

    async def get(self, application_id: UUID) -> AppInstance | None:
        return self._applications.get(application_id)

    async def delete(self, application_id: UUID) -> None:
        self._applications.pop(application_id, None)
