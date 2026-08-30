from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from .dtos import LoadedTemplate, TemplateAsset, TemplateDetails, TemplateSummary
from .errors import (
    DuplicateTemplateError,
    InvalidTemplateError,
    TemplateAssetNotFoundError,
    TemplateError,
    TemplateNotFoundError,
)
from .model import AppTemplate


class AbstractTemplateService(ABC):

    @abstractmethod
    def list(self) -> list[TemplateSummary]:
        raise NotImplementedError

    @abstractmethod
    def get(self, name: str) -> TemplateDetails:
        raise NotImplementedError

    @abstractmethod
    def exists(self, name: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def get_logo(self, name: str) -> TemplateAsset:
        raise NotImplementedError

    @abstractmethod
    def get_asset(self, name: str, asset: str) -> TemplateAsset:
        raise NotImplementedError

    @abstractmethod
    def reload(self) -> None:
        raise NotImplementedError


class FileSystemTemplateService(AbstractTemplateService):

    TEMPLATE_FILE = "template.yaml"

    MEDIA_TYPES = {
        ".svg": "image/svg+xml",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".md": "text/markdown; charset=utf-8",
        ".txt": "text/plain; charset=utf-8",
        ".json": "application/json",
        ".yaml": "application/yaml",
        ".yml": "application/yaml",
    }

    def __init__(
        self,
        root: str | Path,
        api_base_path: str = "/api/templates",
    ):
        self.root = Path(root).resolve()
        self.api_base_path = api_base_path.rstrip("/")

        self._templates: dict[str, LoadedTemplate] = {}

        self.reload()


    def list(self) -> list[TemplateSummary]:
        result = [
            self._to_summary(loaded.template)
            for loaded in self._templates.values()
        ]

        return sorted(
            result,
            key=lambda item: item.display_name.lower(),
        )

    def get(self, name: str) -> TemplateDetails:
        loaded = self._get_loaded(name)
        template = loaded.template

        return TemplateDetails(
            name=template.metadata.name,
            display_name=template.spec.displayName,
            summary=template.spec.summary,
            version=template.spec.version,
            author=template.spec.author,
            tags=template.spec.tags,
            logo_url=self._logo_url(template),
            description_markdown=self._load_description(loaded),
            categories=template.spec.categories,
            configuration_schema=self._get_configuration_schema(template),
            variants=template.spec.variants,
            application=template.spec.application,
        )

    def exists(self, name: str) -> bool:
        return name in self._templates

    def get_logo(self, name: str) -> TemplateAsset:
        loaded = self._get_loaded(name)

        logo = loaded.template.spec.logo

        if logo is None:
            raise TemplateAssetNotFoundError(name, "logo")

        return self._resolve_asset(
            loaded=loaded,
            asset=logo.file,
        )

    def get_asset(
        self,
        name: str,
        asset: str,
    ) -> TemplateAsset:
        loaded = self._get_loaded(name)

        return self._resolve_asset(
            loaded=loaded,
            asset=asset,
        )

    def reload(self) -> None:
        if not self.root.exists():
            raise TemplateError(
                f"Template directory does not exist: {self.root}"
            )

        if not self.root.is_dir():
            raise TemplateError(
                f"Template root is not a directory: {self.root}"
            )

        templates: dict[str, LoadedTemplate] = {}

        for template_file in sorted(
            self.root.glob(f"*/{self.TEMPLATE_FILE}")
        ):
            loaded = self._load_template(template_file)

            name = loaded.template.metadata.name

            if name in templates:
                raise DuplicateTemplateError(
                    f"Duplicate template name '{name}'"
                )

            templates[name] = loaded

        self._templates = templates

    def _load_template(
        self,
        template_file: Path,
    ) -> LoadedTemplate:
        try:
            raw = yaml.safe_load(
                template_file.read_text(encoding="utf-8")
            )

        except OSError as exc:
            raise InvalidTemplateError(
                f"Could not read template file '{template_file}': {exc}"
            ) from exc

        except yaml.YAMLError as exc:
            raise InvalidTemplateError(
                f"Invalid YAML in '{template_file}': {exc}"
            ) from exc

        if raw is None:
            raise InvalidTemplateError(
                f"Template file is empty: {template_file}"
            )

        if not isinstance(raw, dict):
            raise InvalidTemplateError(
                f"Template root must be an object: {template_file}"
            )

        try:
            template = AppTemplate.model_validate(raw)

        except ValidationError as exc:
            raise InvalidTemplateError(
                f"Invalid template '{template_file}':\n{exc}"
            ) from exc

        self._validate_template(
            template=template,
            template_file=template_file,
        )

        return LoadedTemplate(
            template=template,
            directory=template_file.parent.resolve(),
        )

    def _validate_template(
        self,
        template: AppTemplate,
        template_file: Path,
    ) -> None:
        if template.apiVersion != "skip.io/v1alpha1":
            raise InvalidTemplateError(
                f"{template_file}: unsupported apiVersion "
                f"'{template.apiVersion}'"
            )

        if template.kind != "AppTemplate":
            raise InvalidTemplateError(
                f"{template_file}: expected kind 'AppTemplate', "
                f"got '{template.kind}'"
            )

        if (
            template.spec.description is not None
            and template.spec.description.file is not None
        ):
            description_path = self._safe_path(
                template_file.parent,
                template.spec.description.file,
            )

            if not description_path.is_file():
                raise InvalidTemplateError(
                    f"{template_file}: description file not found: "
                    f"{template.spec.description.file}"
                )

        if template.spec.logo is not None:
            logo_path = self._safe_path(
                template_file.parent,
                template.spec.logo.file,
            )

            if not logo_path.is_file():
                raise InvalidTemplateError(
                    f"{template_file}: logo file not found: "
                    f"{template.spec.logo.file}"
                )

    def _to_summary(
        self,
        template: AppTemplate,
    ) -> TemplateSummary:
        return TemplateSummary(
            name=template.metadata.name,
            display_name=template.spec.displayName,
            summary=template.spec.summary,
            version=template.spec.version,
            author=template.spec.author,
            tags=template.spec.tags,
            logo_url=self._logo_url(template),
        )

    def _logo_url(
        self,
        template: AppTemplate,
    ) -> str | None:
        if template.spec.logo is None:
            return None

        return (
            f"{self.api_base_path}/"
            f"{template.metadata.name}/logo"
        )

    @staticmethod
    def _get_configuration_schema(
        template: AppTemplate,
    ) -> dict[str, Any]:
        schema = template.spec.configuration.get("schema")

        if schema is None:
            return {}

        if not isinstance(schema, dict):
            raise InvalidTemplateError(
                f"Template '{template.metadata.name}' has an invalid "
                f"configuration.schema"
            )

        return schema

    def _load_description(
        self,
        loaded: LoadedTemplate,
    ) -> str | None:
        description = loaded.template.spec.description

        if description is None:
            return None

        if description.inline is not None:
            return description.inline

        if description.file is None:
            raise InvalidTemplateError(
                f"Template '{loaded.template.metadata.name}' description "
                "must define either 'file' or 'inline'"
            )

        if description.format != "markdown":
            raise InvalidTemplateError(
                f"Template '{loaded.template.metadata.name}' uses "
                f"unsupported description format "
                f"'{description.format}'"
            )

        path = self._safe_path(
            loaded.directory,
            description.file,
        )

        if not path.is_file():
            raise InvalidTemplateError(
                f"Description file not found: {path}"
            )

        try:
            return path.read_text(encoding="utf-8")

        except OSError as exc:
            raise TemplateError(
                f"Could not read description '{path}': {exc}"
            ) from exc

    def _resolve_asset(
        self,
        loaded: LoadedTemplate,
        asset: str,
    ) -> TemplateAsset:
        path = self._safe_path(
            loaded.directory,
            asset,
        )

        if not path.is_file():
            raise TemplateAssetNotFoundError(
                loaded.template.metadata.name,
                asset,
            )

        media_type = self.MEDIA_TYPES.get(
            path.suffix.lower(),
            "application/octet-stream",
        )

        return TemplateAsset(
            path=path,
            media_type=media_type,
        )

    def _get_loaded(
        self,
        name: str,
    ) -> LoadedTemplate:
        try:
            return self._templates[name]

        except KeyError as exc:
            raise TemplateNotFoundError(name) from exc

    def _safe_path(
        self,
        directory: Path,
        relative_path: str,
    ) -> Path:
        """
        Resolve a path while preventing '../' traversal outside
        the template directory.
        """

        if Path(relative_path).is_absolute():
            raise InvalidTemplateError(
                f"Absolute asset paths are not allowed: {relative_path}"
            )

        directory = directory.resolve()
        path = (directory / relative_path).resolve()

        try:
            path.relative_to(directory)

        except ValueError as exc:
            raise InvalidTemplateError(
                f"Path escapes template directory: {relative_path}"
            ) from exc

        return path
