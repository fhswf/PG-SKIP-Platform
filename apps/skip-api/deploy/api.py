import os
from functools import lru_cache

from fastapi import APIRouter, Depends, Header, HTTPException, Response

from templates.api import get_template_service
from templates.errors import TemplateNotFoundError

from .dtos import DeployRequest, Deployment
from .errors import (
    DeploymentConflictError,
    DeploymentForbiddenError,
    DeploymentNotFoundError,
    InvalidDeploymentError,
)
from .service import KubernetesDeployService


def require_user(x_user: str = Header(...)) -> str:
    return x_user


@lru_cache
def get_deploy_service() -> KubernetesDeployService:
    allowed_namespaces = {
        item.strip()
        for item in os.environ.get("ALLOWED_NAMESPACES", "team-data").split(",")
        if item.strip()
    }
    return KubernetesDeployService(get_template_service(), allowed_namespaces)


router = APIRouter(prefix="/api/apps", tags=["Applications"])


def _translate_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (TemplateNotFoundError, DeploymentNotFoundError)):
        return HTTPException(404, str(exc))
    if isinstance(exc, DeploymentForbiddenError):
        return HTTPException(403, str(exc))
    if isinstance(exc, DeploymentConflictError):
        return HTTPException(409, str(exc))
    return HTTPException(422, str(exc))


@router.post("", status_code=201, response_model=Deployment)
def deploy(
    request: DeployRequest,
    user: str = Depends(require_user),
    service: KubernetesDeployService = Depends(get_deploy_service),
) -> Deployment:
    try:
        return service.deploy(request, user)
    except (
        TemplateNotFoundError,
        InvalidDeploymentError,
        DeploymentForbiddenError,
        DeploymentConflictError,
    ) as exc:
        raise _translate_error(exc) from exc


@router.get("", response_model=list[Deployment])
def list_deployments(
    user: str = Depends(require_user),
    service: KubernetesDeployService = Depends(get_deploy_service),
) -> list[Deployment]:
    return service.list(user)


@router.get("/{template}/{namespace}/{name}", response_model=Deployment)
def deployment_status(
    template: str,
    namespace: str,
    name: str,
    user: str = Depends(require_user),
    service: KubernetesDeployService = Depends(get_deploy_service),
) -> Deployment:
    try:
        return service.get(template, namespace, name, user)
    except (
        TemplateNotFoundError,
        DeploymentNotFoundError,
        DeploymentForbiddenError,
        InvalidDeploymentError,
    ) as exc:
        raise _translate_error(exc) from exc


@router.delete("/{template}/{namespace}/{name}", status_code=204)
def delete_deployment(
    template: str,
    namespace: str,
    name: str,
    user: str = Depends(require_user),
    service: KubernetesDeployService = Depends(get_deploy_service),
) -> Response:
    try:
        service.delete(template, namespace, name, user)
    except (
        TemplateNotFoundError,
        DeploymentNotFoundError,
        DeploymentForbiddenError,
        InvalidDeploymentError,
    ) as exc:
        raise _translate_error(exc) from exc
    return Response(status_code=204)
