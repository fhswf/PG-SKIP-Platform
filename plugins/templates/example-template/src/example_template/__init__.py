from pydantic import BaseModel
from skip_sdk import ApplicationSpec, Template


class ExampleTemplateConfig(BaseModel):
    pass


class ExampleTemplate(Template[ExampleTemplateConfig]):
    @classmethod
    def name(cls) -> str:
        return "Example Template"

    @classmethod
    def version(cls) -> str:
        return "0.1.0"

    @classmethod
    def description(cls) -> str:
        return "Das ist ein Beispiel-Template"

    @classmethod
    def config_model(cls) -> type[ExampleTemplateConfig]:
        """Pydantic config model used by this template."""
        raise NotImplementedError

    def build(self, config: ExampleTemplateConfig) -> ApplicationSpec:
        return AppliationSpec()
