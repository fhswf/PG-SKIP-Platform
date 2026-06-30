from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol

from skip_sdk.application_spec import ApplicationSpec
from .definition import ApplicationDefinition, ApplicationState, DeploymentDefinition, DeploymentState


class ApplicationRepositoryError(Exception):
    pass


class ApplicationNotFoundError(ApplicationRepositoryError):
    pass


class DuplicateApplicationError(ApplicationRepositoryError):
    pass



class ApplicationRepository(Protocol):
    def add(self, application: ApplicationDefinition) -> None: ...

    def get(self, application_name: str) -> ApplicationDefinition: ...

    def list(self) -> list[ApplicationDefinition]: ...

    def delete(self, application_name: str) -> None: ...
    
    def clear(self) -> None: ...

    def update(self, application_name: str, updated_application: ApplicationDefinition) -> None: ...


class DeploymentRepository(Protocol):
    def add(self, deployment: DeploymentDefinition) -> None: ...

    def get(self, app_name: str) -> DeploymentDefinition: ...

    def list(self) -> list[DeploymentDefinition]: ...

    def update(self, app_name: str, updated_deployment: DeploymentDefinition) -> None: ...

    def delete(self, app_name: str) -> None: ...

    def clear(self) -> None: ...


class InMemoryApplicationRepository(ApplicationRepository):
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
        
    def update(self, application_name: str, updated_application: ApplicationDefinition) -> None:
        if application_name not in self._applications:
            raise ApplicationNotFoundError(
                f"Unknown application: {application_name!r}"
            )
        self._applications[application_name] = updated_application
    
    def clear(self) -> None:
        self._applications.clear()


class InMemoryDeploymentRepository(DeploymentRepository):
    def __init__(self) -> None:
        self._deployments: dict[str, DeploymentDefinition] = {}

    def add(self, deployment: DeploymentDefinition) -> None:
        self._deployments[deployment.app_name] = deployment

    def get(self, app_name: str) -> DeploymentDefinition:
        try:
            return self._deployments[app_name]
        except KeyError:
            raise ApplicationNotFoundError(
                f"Unknown deployment: {app_name!r}"
            ) from None

    def list(self) -> list[DeploymentDefinition]:
        return list(self._deployments.values())

    def update(self, app_name: str, updated_deployment: DeploymentDefinition) -> None:
        if app_name not in self._deployments:
            raise ApplicationNotFoundError(
                f"Unknown deployment: {app_name!r}"
            )
        self._deployments[app_name] = updated_deployment

    def delete(self, app_name: str) -> None:
        try:
            del self._deployments[app_name]
        except KeyError:
            raise ApplicationNotFoundError(
                f"Unknown deployment: {app_name!r}"
            ) from None
    def clear(self) -> None:
        self._deployments.clear()