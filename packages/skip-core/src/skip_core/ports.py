from typing import Protocol, Generic, TypeVar

from pydantic import BaseModel
from skip_core.component import Component
from dataclasses import dataclass
from typing import Generic, TypeVar

from skip_core.dependencies import DependencyContainer


PlatformContextT = TypeVar("PlatformContextT")
ContractT = TypeVar("ContractT")
ConfigT = TypeVar("ConfigT")


@dataclass(frozen=True, slots=True)
class ComponentRenderContext(Generic[PlatformContextT]):
    instance_name: str
    """ Name der konkreten Komponenteninstanz im Bundle """

    bindings: DependencyContainer
    """ Für diese Komponenteninstanz aufgelöste und injizierte Contract-Implementierungen """

    platform: PlatformContextT
    """ Kontext des konkreten Render-Ziels, beispielsweise Kubernetes-Namespace und Cluster-Domain. """

    def require_binding(
        self,
        interface: type[ContractT],
        *,
        name: str = "default",
    ) -> ContractT:
        """Liefert ein erforderliches Binding.

        Löst einen Fehler aus, wenn das Binding nicht injiziert wurde.
        """

        return self.bindings.require(
            interface,
            name=name,
        )

    def get_binding(
        self,
        interface: type[ContractT],
        *,
        name: str = "default",
    ) -> ContractT | None:
        """Liefert ein optionales Binding."""

        return self.bindings.get(
            interface,
            name=name,
        )


class RenderService(
    Protocol[PlatformContextT],
):
    """Port zum Rendern einer Komponente in ein Zielformat."""

    @property
    def target(self) -> str:
        """Eindeutiger Name des Render-Ziels."""
        ...

    def render(
        self,
        component: Component[ConfigT],
        config: ConfigT,
        *,
        context: ComponentRenderContext[PlatformContextT],
    ) -> str:
        """Rendert eine Komponenteninstanz."""
        ...
