from typing import Any, TypeVar, cast
from dataclasses import dataclass


T = TypeVar("T")

DEFAULT_DEPENDENCY_NAME = "default"


class DependencyNotFoundError(Exception):
    pass


class DependencyContainer:
    """
    Ein generischer Container in dem wir die Platzformfähigkeiten (Capabilities) speichern. Dies können dann später in
    die Komponenten injiziert werden.
    """

    def __init__(self) -> None:
        self._dependencies: dict[tuple[type[Any], str], Any] = {}

    def bind(
        self,
        interface: type[T],
        implementation: T,
        *,
        name: str = DEFAULT_DEPENDENCY_NAME,
    ) -> None:
        """
        Methode zum Speichern von Abhängigkeiten im Container. Als Schlüssel nehmen wir die Kombination sowie den Typ
        der Abhängigkeit.
        """
        key = (interface, name)

        if key in self._dependencies:
            raise ValueError(
                f"Dependency {interface.__name__!r}with name {name!r} already exists"
            )

        # TODO: Hier sollte vorher überprüft werden, ob die Implementierung tatsächlich dem Interface entspricht
        self._dependencies[key] = implementation

    def require(self, interface: type[T], *, name: str = DEFAULT_DEPENDENCY_NAME) -> T:
        try:
            value = self._dependencies[(interface, name)]
        except KeyError as e:
            raise DependencyNotFoundError(
                f"Dependency {interface.__name__!r}with name {name!r} does not exist"
            ) from e

        return cast(T, value)

    def get(self, interface: type[T], name: str = DEFAULT_DEPENDENCY_NAME) -> T | None:
        self._dependencies.get((interface, name))


@dataclass(frozen=True)
class DependencySpec:
    name: str
    interface: type[Any]
    required: bool = True


@dataclass(frozen=True)
class ContractRequirement:
    name: str
    interface: type[Any]