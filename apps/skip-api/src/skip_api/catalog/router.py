from fastapi import APIRouter, Depends, HTTPException
from typing import Annotated

from .dependencies import get_catalog_service
from .dtos import ConfigurationRequest
from .models import AppTemplate, ConfigurationResult, InstantiationPlan
from .service import CatalogService, InvalidConfigurationError

router = APIRouter(prefix="/catalog", tags=["Catalog"])


CatalogDependency = Annotated[
    CatalogService,
    Depends(get_catalog_service),
]


@router.get("/templates", response_model=list[AppTemplate])
async def list_templates(service: CatalogDependency):
    return await service.list_templates()


@router.get("/templates/{template_id}", response_model=AppTemplate)
async def get_template(
    template_id: str,
    service: CatalogDependency,
):
    template = await service.get_template(template_id)

    if template is None:
        raise HTTPException(404, "Template not found")

    return template


@router.post("/templates/{template_id}/configuration/validate", response_model=ConfigurationResult)
async def validate_configuration(template_id: str, request: ConfigurationRequest, service: CatalogDependency):
    result = await service.validate_configuration(
        template_id,
        request.values,
    )

    if result is None:
        raise HTTPException(404, "Template not found")

    return result


@router.post(
    "/templates/{template_id}/configuration/plan",
    response_model=InstantiationPlan,
)
async def create_instantiation_plan(
    template_id: str,
    request: ConfigurationRequest,
    service: CatalogDependency,
):
    try:
        plan = await service.create_instantiation_plan(
            template_id,
            request.values,
        )
    except InvalidConfigurationError as error:
        raise HTTPException(
            status_code=422,
            detail=error.result.model_dump(),
        ) from error

    if plan is None:
        raise HTTPException(404, "Template not found")

    return plan
