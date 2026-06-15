from typing import Iterable, Protocol

from .definition import TemplateDefinition
from .errors import DuplicateTemplateError, TemplateNotFoundError


class TemplateRepository(Protocol):
    def add(self, template: TemplateDefinition) -> None: ...

    def get(self, template_id: str) -> TemplateDefinition: ...

    def list(self) -> list[TemplateDefinition]: ...

    def clear(self) -> None: ...


class InMemoryTemplateRepository:
    def __init__(self) -> None:
        self._templates: dict[str, TemplateDefinition] = {}

    def add(self, template: TemplateDefinition) -> None:
        if template.id in self._templates:
            raise DuplicateTemplateError(f"Duplicate template id: {template.id!r}")

        self._templates[template.id] = template

    def add_many(self, templates: Iterable[TemplateDefinition]) -> None:
        for template in templates:
            self.add(template)

    def get(self, template_id: str) -> TemplateDefinition:
        try:
            return self._templates[template_id]
        except KeyError:
            raise TemplateNotFoundError(f"Unknown template: {template_id!r}") from None

    def list(self) -> list[TemplateDefinition]:
        return list(self._templates.values())

    def clear(self) -> None:
        self._templates.clear()