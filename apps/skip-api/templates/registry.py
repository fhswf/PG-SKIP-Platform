from dataclasses import dataclass
from importlib.metadata import EntryPoint, entry_points
from inspect import isclass
from typing import Any

from pydantic import BaseModel
from skip_sdk import ApplicationSpec, Template

TEMPLATE_ENTRY_POINT_GROUP = "skip_sdk.templates"


@dataclass(frozen=True)
class TemplateDefinition:
    id: str
    cls: type[Template[Any]]
    config_model: type[BaseModel]
    entry_point: EntryPoint

    @property
    def name(self) -> str:
        return self.cls.name()

    @property
    def version(self) -> str:
        return self.cls.version()

    @property
    def description(self) -> str:
        return self.cls.description()


class TemplateRegistry:
    def __init__(self) -> None:
        self._templates: dict[str, TemplateDefinition] = {}

    def discover(self) -> None:
        for ep in entry_points(group=TEMPLATE_ENTRY_POINT_GROUP):
            obj = ep.load()

            if not isclass(obj):
                raise TypeError(
                    f"Template entry point {ep.name!r} must point to a class, "
                    f"got {type(obj).__name__}"
                )

            if not issubclass(obj, Template):
                raise TypeError(
                    f"Template entry point {ep.name!r} must subclass Template"
                )

            template_cls: type[Template[Any]] = obj
            config_model = template_cls.config_model()

            if not isclass(config_model) or not issubclass(config_model, BaseModel):
                raise TypeError(
                    f"Template {ep.name!r} returned an invalid config_model"
                )

            if ep.name in self._templates:
                raise ValueError(f"Duplicate template plugin id: {ep.name!r}")

            self._templates[ep.name] = TemplateDefinition(
                id=ep.name,
                cls=template_cls,
                config_model=config_model,
                entry_point=ep,
            )

    def list(self) -> list[TemplateDefinition]:
        return list(self._templates.values())

    def get(self, template_id: str) -> TemplateDefinition:
        try:
            return self._templates[template_id]
        except KeyError:
            available = ", ".join(sorted(self._templates))
            raise KeyError(
                f"Unknown template {template_id!r}. Available: {available}"
            ) from None

    def build(self, template_id: str, raw_config: dict[str, Any]) -> ApplicationSpec:
        definition = self.get(template_id)

        # Pydantic v2
        config = definition.config_model.model_validate(raw_config)

        template = definition.cls()
        return template.build(config)
