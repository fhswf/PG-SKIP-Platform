import pytest

from templates.errors import (
    TemplateSourceAlreadyExistsError,
    TemplateSourceNotFoundError,
)
from templates.repository import InMemoryTemplateSourceRepository
from templates.sources import GitHubSourceSpec, LocalSourceSpec


def _github(name: str, repository: str = "org/repo") -> GitHubSourceSpec:
    return GitHubSourceSpec(name=name, type="github", repository=repository)


def test_repository_keeps_insertion_order() -> None:
    repository = InMemoryTemplateSourceRepository(
        [LocalSourceSpec(name="local", path="/templates"), _github("a")]
    )
    repository.add(_github("b"))

    assert [spec.name for spec in repository.list()] == ["local", "a", "b"]


def test_repository_get_update_delete() -> None:
    repository = InMemoryTemplateSourceRepository([_github("a"), _github("b")])

    repository.update("a", _github("renamed", repository="org/other"))

    assert [spec.name for spec in repository.list()] == ["renamed", "b"]
    assert repository.get("renamed").repository == "org/other"

    repository.delete("renamed")
    assert [spec.name for spec in repository.list()] == ["b"]


def test_repository_rejects_duplicates_and_unknown_names() -> None:
    repository = InMemoryTemplateSourceRepository([_github("a"), _github("b")])

    with pytest.raises(TemplateSourceAlreadyExistsError):
        repository.add(_github("a"))
    with pytest.raises(TemplateSourceAlreadyExistsError):
        repository.update("a", _github("b"))
    with pytest.raises(TemplateSourceNotFoundError):
        repository.get("missing")
    with pytest.raises(TemplateSourceNotFoundError):
        repository.update("missing", _github("missing"))
    with pytest.raises(TemplateSourceNotFoundError):
        repository.delete("missing")
