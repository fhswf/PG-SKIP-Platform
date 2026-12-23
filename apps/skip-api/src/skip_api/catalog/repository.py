import json
from jsonschema import Draft7Validator
from pathlib import Path
from typing import Protocol

import yaml

from .models import AppTemplate


class TemplateRepository(Protocol):

    async def list(self) -> list[AppTemplate]: ...

    async def get(
        self,
        template_id: str,
    ) -> AppTemplate | None: ...


class MockTemplateRepository(TemplateRepository):
    async def list(self) -> list[AppTemplate]:
        return []

    async def get(
        self,
        template_id: str,
    ) -> AppTemplate | None:
        return None


class LocalTemplateRepository(TemplateRepository):

    def __init__(self, directory: Path) -> None:
        self._templates: dict[str, AppTemplate] = {}

        for path in directory.iterdir():
            if path.is_dir() and (path / "Chart.yaml").exists():
                template = self._load_template(path)

                if template.id in self._templates:
                    raise ValueError(
                        f"Duplicate template: {template.id}"
                    )

                self._templates[template.id] = template


    async def list(self) -> list[AppTemplate]:
        return list(self._templates.values())

    async def get(
        self,
        template_id: str,
    ) -> AppTemplate | None:
        return self._templates.get(template_id)

    def _validate_bindings(self, template: AppTemplate) -> None:

        properties = template.configuration_schema.get("properties", {})
        required = template.configuration_schema.get("required", [])

        for name, requirement in template.capabilities.items():

            prefix = f"Template '{template.id}', capability '{name}': "

            if requirement.when and requirement.when.parameter not in properties:
                raise ValueError(
                    prefix
                    + f"Invalid condition parameter '{requirement.when.parameter}'"
                )

            for source in requirement.parameter_bindings.values():

                # Bedingte Capabilities duerfen an Felder binden, die nur
                # unter der Bedingung Pflicht sind (if/then im Schema)
                if source not in properties or (
                    source not in required and requirement.when is None
                ):
                    raise ValueError(
                        prefix
                        + f"Invalid capability parameter binding '{source}'"
                    )

    def _load_template(self, path: Path) -> AppTemplate:

        metadata = yaml.safe_load(
            (path / "Chart.yaml").read_text()
        )

        values = yaml.safe_load(
            (path / "values.yaml").read_text()
        )

        schema = json.loads(
            (path / "values.schema.json").read_text()
        )

        configuration_schema = schema["properties"]["configuration"]

        Draft7Validator.check_schema(configuration_schema)



        template = AppTemplate(
            id=metadata["name"],
            name=metadata["name"],
            description=metadata.get("description", ""),
            version=metadata["version"],
            defaults=values.get("configuration", {}),
            configuration_schema=configuration_schema,
            capabilities=values.get("capabilities", {}),
        )

        self._validate_bindings(template)

        return template
