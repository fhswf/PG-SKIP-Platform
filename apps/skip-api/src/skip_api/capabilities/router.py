from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from skip_platform.capabilities.models import CapabilityDefinition
from skip_platform.capabilities.registry import CapabilityRegistry

from .dependencies import get_capability_registry
from .dtos import CapabilityDto

router = APIRouter(prefix="/capabilities", tags=["Capabilities"])


RegistryDependency = Annotated[
    CapabilityRegistry,
    Depends(get_capability_registry),
]


def _to_dto(definition: CapabilityDefinition) -> CapabilityDto:
    return CapabilityDto(
        name=definition.name,
        description=definition.description,
        parameters_schema=definition.parameters_model.model_json_schema(),
    )


@router.get("", response_model=list[CapabilityDto])
async def list_capabilities(registry: RegistryDependency):

    return [
        _to_dto(definition)
        for definition in registry.list_definitions()
    ]


@router.get("/{name}", response_model=CapabilityDto)
async def get_capability(name: str, registry: RegistryDependency):
    try:
        definition = registry.get_definition(name)
    except KeyError:
        raise HTTPException(404, "Capability not found") from None

    return _to_dto(definition)
