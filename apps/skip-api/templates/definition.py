from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from skip_sdk import Template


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
