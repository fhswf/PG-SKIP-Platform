from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status

from ..catalog.service import InvalidConfigurationError
from .dependencies import get_application_service
from .dtos import CreateApplicationRequest
from .models import AppInstance, ApplicationView
from .provisioner import ProvisioningError
from .service import ApplicationNameConflictError, ApplicationService

router = APIRouter(prefix="/applications", tags=["Applications"])


ApplicationDependency = Annotated[
    ApplicationService,
    Depends(get_application_service),
]


@router.get("", response_model=list[ApplicationView])
async def list_applications(service: ApplicationDependency):
    return await service.describe_applications()


@router.get("/{application_id}", response_model=ApplicationView)
async def get_application(
    application_id: UUID,
    service: ApplicationDependency,
):
    application = await service.describe_application(application_id)

    if application is None:
        raise HTTPException(404, "Application not found")

    return application


@router.post(
    "",
    response_model=AppInstance,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_application(
    request: CreateApplicationRequest,
    service: ApplicationDependency,
    background_tasks: BackgroundTasks,
):
    try:
        application = await service.create_application(request)
    except InvalidConfigurationError as error:
        raise HTTPException(
            status_code=422,
            detail=error.result.model_dump(),
        ) from error
    except ApplicationNameConflictError as error:
        raise HTTPException(
            status_code=409,
            detail=f"Application name '{request.name}' is already in use",
        ) from error

    if application is None:
        raise HTTPException(404, "Template not found")

    background_tasks.add_task(service.provision_application, application.id)

    return application


@router.delete(
    "/{application_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_application(
    application_id: UUID,
    service: ApplicationDependency,
):
    try:
        deleted = await service.delete_application(application_id)
    except ProvisioningError as error:
        raise HTTPException(502, str(error)) from error

    if not deleted:
        raise HTTPException(404, "Application not found")
