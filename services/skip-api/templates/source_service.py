from collections.abc import Callable
from pathlib import Path

from .dtos import (
    GitHubTemplateSourceRequest,
    TemplateReloadResult,
    TemplateSourceDto,
    TemplateSourceMutationResult,
)
from .errors import TemplateSourceError
from .repository import SourceSpec, TemplateSourceRepository
from .service import AbstractTemplateService
from .sources import (
    GitHubSourceSpec,
    LocalSourceSpec,
    TemplateLoader,
    build_loader,
)

LoaderFactory = Callable[[SourceSpec], TemplateLoader]


class TemplateSourceService:
    """Verwaltet Template-Quellen und haelt den Katalog danach aktuell.

    Eine Quelle, die sich nicht laden laesst, bleibt gespeichert; der Fehler
    steht im Reload-Ergebnis (wie bei einer fehlerhaft konfigurierten Quelle).
    """

    def __init__(
        self,
        repository: TemplateSourceRepository,
        template_service: AbstractTemplateService,
        cache_dir: Path,
        loader_factory: LoaderFactory | None = None,
    ) -> None:
        self.repository = repository
        self.template_service = template_service
        self._loader_factory = loader_factory or (
            lambda spec: build_loader(spec, cache_dir)
        )

    def list(self) -> list[TemplateSourceDto]:
        return [to_dto(spec) for spec in self.repository.list()]

    def create(
        self, request: GitHubTemplateSourceRequest
    ) -> TemplateSourceMutationResult:
        spec = self.repository.add(_to_spec(request))
        return TemplateSourceMutationResult(
            source=to_dto(spec), reload=self.apply()
        )

    def update(
        self, name: str, request: GitHubTemplateSourceRequest
    ) -> TemplateSourceMutationResult:
        current = self.repository.get(name)
        if not isinstance(current, GitHubSourceSpec):
            raise TemplateSourceError(
                f"Template source '{name}' is managed by configuration"
            )
        # Konfigurierte Token-/API-Einstellungen bleiben erhalten
        spec = current.model_copy(
            update={
                "name": request.name,
                "repository": request.repository,
                "ref": request.ref,
                "path": request.path,
            }
        )
        self.repository.update(name, spec)
        return TemplateSourceMutationResult(
            source=to_dto(spec), reload=self.apply()
        )

    def delete(self, name: str) -> TemplateReloadResult:
        self.repository.delete(name)
        return self.apply()

    def apply(self) -> TemplateReloadResult:
        return self.template_service.replace_loaders(
            [self._loader_factory(spec) for spec in self.repository.list()]
        )


def to_dto(spec: SourceSpec) -> TemplateSourceDto:
    if isinstance(spec, LocalSourceSpec):
        return TemplateSourceDto(name=spec.name, type="local", path=spec.path)
    return TemplateSourceDto(
        name=spec.name,
        type="github",
        repository=spec.repository,
        ref=spec.ref,
        path=spec.path,
        editable=True,
    )


def _to_spec(request: GitHubTemplateSourceRequest) -> GitHubSourceSpec:
    return GitHubSourceSpec(
        name=request.name,
        type="github",
        repository=request.repository,
        ref=request.ref,
        path=request.path,
    )
