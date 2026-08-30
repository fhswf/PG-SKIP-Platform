from typing import Any

from pydantic import BaseModel, Field, model_validator


class Author(BaseModel):
    name: str


class TemplateMetadata(BaseModel):
    name: str


class DescriptionSpec(BaseModel):
    format: str = "markdown"
    file: str | None = None
    inline: str | None = None


class LogoSpec(BaseModel):
    file: str


class AppTemplateSpec(BaseModel):
    displayName: str
    summary: str | None = None
    version: str

    author: Author | None = None

    categories: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)

    description: DescriptionSpec | None = None
    logo: LogoSpec | None = None

    configuration: dict[str, Any] = Field(default_factory=dict)
    variants: dict[str, Any] = Field(default_factory=dict)
    application: dict[str, Any] = Field(default_factory=dict)


class AppTemplate(BaseModel):
    apiVersion: str
    kind: str
    metadata: TemplateMetadata
    spec: AppTemplateSpec

    @model_validator(mode="before")
    @classmethod
    def normalize_catalog_metadata(cls, value: Any) -> Any:
        """Accept both the current and legacy on-disk catalog layouts."""
        if not isinstance(value, dict):
            return value

        metadata = value.get("metadata")
        spec = value.get("spec")
        if not isinstance(metadata, dict) or not isinstance(spec, dict):
            return value

        normalized = dict(value)
        normalized_spec = dict(spec)
        field_map = {
            "displayName": "displayName",
            "summary": "summary",
            "templateVersion": "version",
            "author": "author",
            "categories": "categories",
            "tags": "tags",
        }
        for source, target in field_map.items():
            if target not in normalized_spec and source in metadata:
                normalized_spec[target] = metadata[source]

        normalized["spec"] = normalized_spec
        return normalized
