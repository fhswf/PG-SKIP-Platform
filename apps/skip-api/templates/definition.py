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

@dataclass(frozen=True)
class ApplicationDefinition:
    app_name: str
    template_id: str
    spec: ApplicationSpec
    config: dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    state: ApplicationState = ApplicationState.CREATED

    @property
    def name(self) -> str:
        return self.app_name
    @property
    def template_id(self) -> str:
        return self.template_id
    @property
    def spec(self) -> ApplicationSpec:
        return self.spec
    @property
    def config(self) -> dict[str, Any]:
        return self.config
    @property
    def created_at(self) -> datetime:
        return self.created_at
    @property
    def deployment_state(self) -> ApplicationState:
        return self.state