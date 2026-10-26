from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import FileResponse

from auth.dtos import AuthenticatedUser
from auth.oidc import get_current_user
from auth.service import is_admin

from .dtos import (
    GitHubTemplateSourceRequest,
    TemplateDetails,
    TemplateReloadResult,
    TemplateSourceDto,
    TemplateSourceMutationResult,
    TemplateSummary,
)
from .errors import (
    InvalidTemplateError,
    TemplateAssetNotFoundError,
    TemplateNotFoundError,
    TemplateSourceAlreadyExistsError,
    TemplateSourceError,
    TemplateSourceNotFoundError,
)
from .repository import InMemoryTemplateSourceRepository, TemplateSourceRepository
from .service import AbstractTemplateService, FileSystemTemplateService
from .source_service import TemplateSourceService
from .sources import (
    build_loader,
    load_source_specs_from_env,
    template_cache_dir_from_env,
)

DEFAULT_TEMPLATES_ROOT = Path(__file__).resolve().parents[3] / "templates"


@lru_cache
def get_template_source_repository() -> TemplateSourceRepository:
    # Vorbelegt aus der Konfiguration; Aenderungen gehen bei Neustart verloren
    return InMemoryTemplateSourceRepository(
        load_source_specs_from_env(DEFAULT_TEMPLATES_ROOT)
    )


@lru_cache
def get_template_service() -> AbstractTemplateService:
    cache_dir = template_cache_dir_from_env()
    return FileSystemTemplateService(
        [
            build_loader(spec, cache_dir)
            for spec in get_template_source_repository().list()
        ]
    )


@lru_cache
def get_template_source_service() -> TemplateSourceService:
    return TemplateSourceService(
        get_template_source_repository(),
        get_template_service(),
        template_cache_dir_from_env(),
    )


def require_admin(
    user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    if not is_admin(user):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only administrators may manage template sources"
        )
    return user


router = APIRouter(
    prefix="/api/templates",
    tags=["Templates"],
    dependencies=[Depends(get_current_user)],
)


@router.get("", response_model=list[TemplateSummary])
def list_templates(
    service: AbstractTemplateService = Depends(get_template_service),
) -> list[TemplateSummary]:
    return service.list()


@router.post("/reload", response_model=TemplateReloadResult)
def reload_templates(
    service: AbstractTemplateService = Depends(get_template_service),
) -> TemplateReloadResult:
    return service.reload()


@router.get("/{name}", response_model=TemplateDetails)
def template_details(
    name: str,
    service: AbstractTemplateService = Depends(get_template_service),
) -> TemplateDetails:
    try:
        return service.get(name)
    except TemplateNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{name}/schema")
def template_schema(
    name: str,
    service: AbstractTemplateService = Depends(get_template_service),
) -> dict:
    try:
        details = service.get(name)
    except TemplateNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"schema": details.configuration_schema, "formHints": details.form_hints}


@router.get("/{name}/logo", response_class=FileResponse)
def template_logo(
    name: str,
    service: AbstractTemplateService = Depends(get_template_service),
) -> FileResponse:
    try:
        asset = service.get_logo(name)
    except (TemplateNotFoundError, TemplateAssetNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidTemplateError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FileResponse(asset.path, media_type=asset.media_type)


@router.get("/{name}/assets/{asset_path:path}", response_class=FileResponse)
def template_asset(
    name: str,
    asset_path: str,
    service: AbstractTemplateService = Depends(get_template_service),
) -> FileResponse:
    try:
        asset = service.get_asset(name, asset_path)
    except (TemplateNotFoundError, TemplateAssetNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidTemplateError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FileResponse(asset.path, media_type=asset.media_type)


sources_router = APIRouter(
    prefix="/api/template-sources",
    tags=["Template Sources"],
    dependencies=[Depends(require_admin)],
)


def _translate_source_error(exc: Exception) -> HTTPException:
    if isinstance(exc, TemplateSourceNotFoundError):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    if isinstance(exc, TemplateSourceAlreadyExistsError):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, TemplateSourceError):
        return HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    return HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc))


@sources_router.get("", response_model=list[TemplateSourceDto])
def list_template_sources(
    service: TemplateSourceService = Depends(get_template_source_service),
) -> list[TemplateSourceDto]:
    return service.list()


@sources_router.post(
    "",
    response_model=TemplateSourceMutationResult,
    status_code=status.HTTP_201_CREATED,
)
def create_template_source(
    body: GitHubTemplateSourceRequest,
    service: TemplateSourceService = Depends(get_template_source_service),
) -> TemplateSourceMutationResult:
    try:
        return service.create(body)
    except Exception as exc:
        raise _translate_source_error(exc) from exc


@sources_router.put("/{name}", response_model=TemplateSourceMutationResult)
def update_template_source(
    name: str,
    body: GitHubTemplateSourceRequest,
    service: TemplateSourceService = Depends(get_template_source_service),
) -> TemplateSourceMutationResult:
    try:
        return service.update(name, body)
    except Exception as exc:
        raise _translate_source_error(exc) from exc


@sources_router.delete("/{name}", status_code=status.HTTP_204_NO_CONTENT)
def delete_template_source(
    name: str,
    service: TemplateSourceService = Depends(get_template_source_service),
) -> Response:
    try:
        service.delete(name)
    except Exception as exc:
        raise _translate_source_error(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
