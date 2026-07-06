from typing import Generic, TypeVar, ClassVar

from pydantic import BaseModel

from skip_core.ports import RenderService, ComponentRenderContext

ConfigT = TypeVar("ConfigT")
PlatformContextT = TypeVar("PlatformContextT")


class Component(Generic[ConfigT]):
    """Basiskomponente einer Plattformkomponente"""

    type_name: ClassVar[str]
    version: ClassVar[str] = "0.1.0"
    description: ClassVar[str | None] = None
    image: ClassVar[str | None] = None

    config_model: ClassVar[type[BaseModel]]

    def render(
        self,
        config: ConfigT,
        render_service: RenderService[PlatformContextT],
        *,
        context: ComponentRenderContext[PlatformContextT],
    ) -> str:
        validated_config = self.config_model.model_validate(config)

        return render_service.render(self, validated_config, context=context)
