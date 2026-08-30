import os
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from fastapi.responses import FileResponse

from .dtos import TemplateDetails, TemplateSummary
from .errors import (
    InvalidTemplateError,
    TemplateAssetNotFoundError,
    TemplateNotFoundError,
)
from .service import FileSystemTemplateService


def require_user(x_user: str = Header(...)) -> str:
    return x_user


@lru_cache
def get_template_service() -> FileSystemTemplateService:
    default_root = Path(__file__).resolve().parents[3] / "templates"
    return FileSystemTemplateService(os.environ.get("TEMPLATES_DIR", default_root))


router = APIRouter(
    prefix="/api/templates",
    tags=["Templates"],
    dependencies=[Depends(require_user)],
)


@router.get("", response_model=list[TemplateSummary])
def list_templates(
    service: FileSystemTemplateService = Depends(get_template_service),
) -> list[TemplateSummary]:
    return service.list()


@router.post("/reload", status_code=204)
def reload_templates(
    service: FileSystemTemplateService = Depends(get_template_service),
) -> Response:
    service.reload()
    return Response(status_code=204)


@router.get("/{name}", response_model=TemplateDetails)
def template_details(
    name: str,
    service: FileSystemTemplateService = Depends(get_template_service),
) -> TemplateDetails:
    try:
        return service.get(name)
    except TemplateNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{name}/schema")
def template_schema(
    name: str,
    service: FileSystemTemplateService = Depends(get_template_service),
) -> dict:
    try:
        details = service.get(name)
    except TemplateNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"schema": details.configuration_schema, "formHints": {}}


@router.get("/{name}/logo", response_class=FileResponse)
def template_logo(
    name: str,
    service: FileSystemTemplateService = Depends(get_template_service),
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
    service: FileSystemTemplateService = Depends(get_template_service),
) -> FileResponse:
    try:
        asset = service.get_asset(name, asset_path)
    except (TemplateNotFoundError, TemplateAssetNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidTemplateError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FileResponse(asset.path, media_type=asset.media_type)
