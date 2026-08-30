from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from .model import Author, AppTemplate

class ApiModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class TemplateSummary(ApiModel):
    name: str
    display_name: str
    summary: str | None = None
    version: str
    author: Author | None = None
    tags: list[str] = Field(default_factory=list)
    logo_url: str | None = None


class TemplateDetails(TemplateSummary):
    description_markdown: str | None = None
    categories: list[str] = Field(default_factory=list)

    configuration_schema: dict[str, Any] = Field(default_factory=dict)
    variants: dict[str, Any] = Field(default_factory=dict)
    application: dict[str, Any] = Field(default_factory=dict)


@dataclass(frozen=True)
class TemplateAsset:
    path: Path
    media_type: str


@dataclass(frozen=True)
class LoadedTemplate:
    template: AppTemplate
    directory: Path
