from typing import TypeVar

from skip_core.component import Component
from skip_core.ports import ComponentRenderContext, RenderService

ConfigT = TypeVar("ConfigT")
PlatformContextT = TypeVar("PlatformContextT")


def render_component(
    component: Component[ConfigT],
    config: ConfigT,
    render_service: RenderService[PlatformContextT],
    *,
    context: ComponentRenderContext[PlatformContextT],
) -> str:
    """Validiert die Konfiguration einer Komponente und rendert sie über den übergebenen RenderService."""
    validated_config = component.config_model.model_validate(config)

    return render_service.render(component, validated_config, context=context)