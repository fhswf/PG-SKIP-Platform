from typing import Any

from skip_core.component import Component


class ComponentNotRegisteredError(Exception):
    pass


class ComponentRegistry:
    """
    Bildet component_type-Strings (aus ComponentSpec) auf tatsächliche Component-Klassen ab.
    """

    def __init__(self) -> None:
        self._components: dict[str, type[Component[Any]]] = {}

    def register(self, component_type: type[Component[Any]]) -> None:
        type_name = component_type.type_name

        if type_name in self._components:
            raise ValueError(f"Component-Typ {type_name!r} ist bereits registriert")

        self._components[type_name] = component_type

    def resolve(self, type_name: str) -> type[Component[Any]]:
        try:
            return self._components[type_name]
        except KeyError as e:
            raise ComponentNotRegisteredError(f"Component-Typ {type_name!r} ist nicht registriert") from e