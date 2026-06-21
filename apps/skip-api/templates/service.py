from typing import Any

from pydantic import BaseModel
from skip_sdk.application_spec import ApplicationSpec

from .definition import TemplateDefinition, ApplicationDefinition, ApplicationState
from .provider import TemplateProvider
from .repository import TemplateRepository
from .storage import ApplicationStorage


class TemplateService:
    def __init__(
        self,
        provider: TemplateProvider,
        repository: TemplateRepository,
    ) -> None:
        self.provider = provider
        self.repository = repository

    def load_templates(self) -> None:
        for template in self.provider.discover():
            self.repository.add(template)
            
    def reload_templates(self) -> None:
        self.repository.clear()
        self.load_templates()

    def list_templates(self) -> list[TemplateDefinition]:
        return self.repository.list()

    def get_template(self, template_id: str) -> TemplateDefinition:
        return self.repository.get(template_id)

    def get_config_model(self, template_id: str) -> type[BaseModel]:
        template = self.repository.get(template_id)
        return template.config_model

    def validate_config(
        self,
        template_id: str,
        raw_config: dict[str, Any],
    ) -> BaseModel:
        template = self.repository.get(template_id)
        return template.config_model.model_validate(raw_config)

    def build(
        self,
        template_id: str,
        raw_config: dict[str, Any],
    ) -> ApplicationSpec:
        template = self.repository.get(template_id)

        config = template.config_model.model_validate(raw_config)

        instance = template.template_cls()

        return instance.build(config)

class ApplicationService:
    def __init__(
        self,
        application_storage: ApplicationStorage,
    ) -> None:
        self.application_storage = application_storage
    def create_application(self, template_id: str, application_name: str, config: dict[str, Any], spec: ApplicationSpec) -> ApplicationDefinition:
        app_name = application_name
        application = ApplicationDefinition(
            app_name=app_name,
            template_id=template_id,
            config=config,
            spec=spec,
        )
        self.application_storage.add(application)
        
        return self.application_storage.get(app_name)
    def list_applications(self) -> list[ApplicationDefinition]:
        return self.application_storage.list()
    
    def get_application(self, app_name: str) -> ApplicationDefinition:
        return self.application_storage.get(app_name)
    
    def delete_application(self, app_name: str) -> None:
        self.application_storage.delete(app_name)