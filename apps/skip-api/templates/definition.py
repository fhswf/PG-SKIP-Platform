from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from pydantic import BaseModel
from skip_sdk import Template

from skip_sdk.application_spec import ApplicationSpec
from datetime import datetime, timezone


class ApplicationState(str, Enum):
    CREATED = "angelegt"
    RENDERED = "gerendert"
    STARTED = "gestartet"
    STOPPED = "gestoppt"
    FAILED = "fehlgeschlagen"
    ERROR = "fehlerhaft"

class DeploymentState(str, Enum):
    QUEUED = "wartend"
    RUNNING = "laufend"
    SUCCEEDED = "bereitgestellt"
    FAILED = "fehlgeschlagen"

@dataclass(frozen=True)
class TemplateDefinition:
    id: str
    template_cls: type[Template[Any]]

    @property
    def name(self) -> str:
        return self.template_cls.name()

    @property
    def version(self) -> str:
        return self.template_cls.version()

    @property
    def description(self) -> str:
        return self.template_cls.description()

    @property
    def config_model(self) -> type[BaseModel]:
        return self.template_cls.config_model()

@dataclass
class ApplicationDefinition:
    app_name: str
    template_id: str
    spec: ApplicationSpec
    config: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    state: ApplicationState = ApplicationState.CREATED
    manifest: str = ""

    @property
    def name(self) -> str:
        return self.app_name
    @property
    def app_template_id(self) -> str:
        return self.template_id
    @property
    def app_spec(self) -> ApplicationSpec:
        return self.spec
    @property
    def app_config(self) -> dict[str, Any]:
        return self.config
    @property
    def app_created_at(self) -> datetime:
        return self.created_at
    @property
    def app_deployment_state(self) -> ApplicationState:
        return self.state
    @property
    def app_manifest(self) -> str:
        return self.manifest

@dataclass
class DeploymentDefinition:
    app_name: str
    manifest: str
    url: str = ""
    state: DeploymentState = DeploymentState.QUEUED
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    started_at: datetime | None = None
    finished_at: datetime | None = None
    exit_code: int | None = None
    output: str = ""
    error: str = ""

    @property
    def name(self) -> str:
        return self.app_name