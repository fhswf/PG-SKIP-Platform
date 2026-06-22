from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol

from skip_sdk.application_spec import ApplicationSpec
from .definition import ApplicationDefinition, ApplicationState


class ApplicationStorageError(Exception):
    pass


class ApplicationNotFoundError(ApplicationStorageError):
    pass


class DuplicateApplicationError(ApplicationStorageError):
    pass



class ApplicationStorage(Protocol):
    def add(self, application: ApplicationDefinition) -> None: ...

    def get(self, application_name: str) -> ApplicationDefinition: ...

    def list(self) -> list[ApplicationDefinition]: ...

    def delete(self, application_name: str) -> None: ...
    
    def clear(self) -> None: ...


class InMemoryApplicationStorage(ApplicationStorage):
    def __init__(self) -> None:
        self._applications: dict[str, ApplicationDefinition] = {}

    def add(self, application: ApplicationDefinition) -> None:
        if application.app_name in self._applications:
            raise DuplicateApplicationError(
                f"Duplicate application name: {application.app_name!r}"
            )
        application.state = ApplicationState.CREATED
        application.created_at = datetime.now(timezone.utc)
        self._applications[application.app_name] = application

    def get(self, application_name: str) -> ApplicationDefinition:
        try:
            return self._applications[application_name]
        except KeyError:
            raise ApplicationNotFoundError(
                f"Unknown application: {application_name!r}"
            ) from None

    def list(self) -> list[ApplicationDefinition]:
        return list(self._applications.values())

    def delete(self, application_name: str) -> None:
        try:
            del self._applications[application_name]
        except KeyError:
            raise ApplicationNotFoundError(
                f"Unknown application: {application_name!r}"
            ) from None
    
    def clear(self) -> None:
        self._applications.clear()