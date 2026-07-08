from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from skip_core.application_spec import ApplicationSpec, ComponentSpec, ContractBindingSpec
from skip_core.component import Component
from skip_core.registry import ComponentRegistry


class InvalidBindingError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class CompiledComponent:
    """Validierte, plattformunabhängige Darstellung einer einzelnen Komponenteninstanz."""

    instance_name: str
    component_type: type[Component[Any]]
    config: BaseModel


@dataclass(frozen=True, slots=True)
class CompiledApplication:
    """Validierte, plattformunabhängige Darstellung einer gesamten Anwendung."""

    name: str
    components: tuple[CompiledComponent, ...]
    bindings: tuple[ContractBindingSpec, ...]


def compile_application(spec: ApplicationSpec, *, registry: ComponentRegistry) -> CompiledApplication:
    """Prüft und normalisiert eine ApplicationSpec zu einer CompiledApplication.

    Dabei werden Komponenten gegen die Registry aufgelöst, ihre Konfigurationen gegen das jeweilige
    config_model validiert und die Bindings strukturell geprüft (referenzierte Komponenteninstanzen
    müssen existieren). Die tatsächlichen Werte für Plattform-Abhängigkeiten (Secrets, Endpunkte, ...)
    werden erst bei render() injiziert, damit CompiledApplication gefahrlos gespeichert werden kann.
    """
    compiled_components = tuple(
        _compile_component(component_spec, registry) for component_spec in spec.components
    )

    instance_names = {component.instance_name for component in compiled_components}

    for binding in spec.bindings:
        if binding.consumer not in instance_names:
            raise InvalidBindingError(
                f"Reference to unknown binding {binding.consumer!r}"
            )

        if binding.provider not in instance_names:
            raise InvalidBindingError(
                f"Reference to unknown binding {binding.provider!r}"
            )

    return CompiledApplication(
        name=spec.name,
        components=compiled_components,
        bindings=tuple(spec.bindings),
    )


def _compile_component(component_spec: ComponentSpec, registry: ComponentRegistry) -> CompiledComponent:
    component_type = registry.resolve(component_spec.component_type)
    validated_config = component_type.config_model.model_validate(component_spec.config)

    return CompiledComponent(
        instance_name=component_spec.name,
        component_type=component_type,
        config=validated_config,
    )