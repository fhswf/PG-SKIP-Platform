from typing import Any

from .validator import ConfigurationValidator
from .repository import TemplateRepository
from .models import (
    AppTemplate,
    ChartReference,
    ConfigurationResult,
    InstantiationPlan,
)
from .options import OptionsResolver
from .bindings import CapabilityResolver


class InvalidConfigurationError(Exception):

    def __init__(self, result: ConfigurationResult):
        self.result = result
        super().__init__("Invalid configuration")


class CatalogService:

    def __init__(
        self,
        repository: TemplateRepository,
        validator: ConfigurationValidator,
        options_resolver: OptionsResolver,
        capability_resolver: CapabilityResolver
    ):
        self.repository = repository
        self.validator = validator
        self.options_resolver = options_resolver
        self.capability_resolver = capability_resolver

    async def list_templates(self) -> list[AppTemplate]:
        return await self.repository.list()

    async def get_template(
        self,
        template_id: str,
    ) -> AppTemplate | None:

        template = await self.repository.get(template_id)

        if template is None:
            return None

        schema = await self.options_resolver.resolve(
            template.configuration_schema
        )

        return template.model_copy(
            update={"configuration_schema": schema}
        )

    def _validate_template(
        self,
        template: AppTemplate,
        values: dict[str, Any],
    ) -> ConfigurationResult:

        result = self.validator.validate(template, values)

        if not result.valid:
            return result

        capabilities = self.capability_resolver.resolve(
            requirements=template.capabilities,
            configuration=result.values,
        )

        return result.model_copy(
            update={"capabilities": capabilities}
        )

    async def validate_configuration(
        self,
        template_id: str,
        values: dict[str, Any],
    ) -> ConfigurationResult | None:

        template = await self.get_template(template_id)

        if template is None:
            return None

        return self._validate_template(template, values)


    async def create_instantiation_plan(
        self,
        template_id: str,
        values: dict[str, Any],
    ) -> InstantiationPlan | None:

        template = await self.get_template(template_id)

        if template is None:
            return None

        result = self._validate_template(template, values)

        if not result.valid:
            raise InvalidConfigurationError(result)

        return InstantiationPlan(
            template_id=template.id,
            template_version=template.version,
            chart=ChartReference(
                name=template.id,
                version=template.version,
            ),
            configuration=result.values,
            capabilities=result.capabilities or {},
        )
