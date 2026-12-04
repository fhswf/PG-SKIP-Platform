from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from auth.dtos import AuthenticatedUser
from auth.oidc import get_current_user
from templates.api import (
    get_template_service,
    get_template_source_service,
    router,
    sources_router,
)
from templates.repository import InMemoryTemplateSourceRepository
from templates.service import FileSystemTemplateService
from templates.source_service import TemplateSourceService
from templates.sources import GitHubSourceSpec, LocalTemplateLoader

TEMPLATE_YAML = """\
apiVersion: platform.skip.io/v1alpha1
kind: AppTemplate
metadata:
  name: {name}
spec:
  displayName: {name}
  version: "1"
  components:
    - name: app
      image: nginx
"""


def _client(tmp_path: Path, groups: list[str]) -> TestClient:
    # GitHub-Repos werden auf lokale Ordner abgebildet (kein Netzwerk)
    repos = tmp_path / "repos"
    (repos / "org" / "repo" / "templates" / "alpha").mkdir(parents=True)
    (repos / "org" / "repo" / "templates" / "alpha" / "template.yaml").write_text(
        TEMPLATE_YAML.format(name="alpha")
    )

    def loader_factory(spec):
        assert isinstance(spec, GitHubSourceSpec)
        return LocalTemplateLoader(
            spec.name, repos / spec.repository / spec.path
        )

    template_service = FileSystemTemplateService([])
    source_service = TemplateSourceService(
        InMemoryTemplateSourceRepository(),
        template_service,
        tmp_path / "cache",
        loader_factory=loader_factory,
    )

    app = FastAPI()
    app.include_router(router)
    app.include_router(sources_router)
    app.dependency_overrides[get_template_service] = lambda: template_service
    app.dependency_overrides[get_template_source_service] = lambda: source_service
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        username="tester", groups=groups
    )
    return TestClient(app)


def test_admin_manages_github_sources(tmp_path: Path) -> None:
    client = _client(tmp_path, ["skip-admins"])

    created = client.post(
        "/api/template-sources",
        json={"name": "org", "repository": "org/repo", "ref": "main", "path": "/templates/"},
    )
    assert created.status_code == 201
    assert created.json()["source"] == {
        "name": "org",
        "type": "github",
        "repository": "org/repo",
        "ref": "main",
        "path": "templates",
        "editable": True,
    }
    assert created.json()["reload"] == {"templates": 1, "errors": []}
    assert [t["name"] for t in client.get("/api/templates").json()] == ["alpha"]
    assert [s["name"] for s in client.get("/api/template-sources").json()] == ["org"]

    updated = client.put(
        "/api/template-sources/org",
        json={"name": "org", "repository": "org/repo", "path": "missing"},
    )
    assert updated.status_code == 200
    assert updated.json()["source"]["ref"] == "HEAD"
    assert updated.json()["reload"]["templates"] == 0
    assert updated.json()["reload"]["errors"]

    assert client.delete("/api/template-sources/org").status_code == 204
    assert client.get("/api/template-sources").json() == []
    assert client.get("/api/templates").json() == []


def test_source_errors(tmp_path: Path) -> None:
    client = _client(tmp_path, ["skip-admins"])
    body = {"name": "org", "repository": "org/repo"}

    assert client.post("/api/template-sources", json=body).status_code == 201
    assert client.post("/api/template-sources", json=body).status_code == 409
    assert client.put("/api/template-sources/nope", json=body).status_code == 404
    assert client.delete("/api/template-sources/nope").status_code == 404

    invalid = [
        {"name": "Bad Name", "repository": "org/repo"},
        {"name": "x", "repository": "not-a-repo"},
        {"name": "x", "repository": "org/repo", "path": "../etc"},
        # Token und API-URL duerfen nicht von aussen gesetzt werden
        {"name": "x", "repository": "org/repo", "apiUrl": "https://evil.example"},
        {"name": "x", "repository": "org/repo", "tokenEnv": "OIDC_CLIENT_SECRET"},
    ]
    for payload in invalid:
        response = client.post("/api/template-sources", json=payload)
        assert response.status_code == 422, payload


def test_template_sources_require_admin(tmp_path: Path) -> None:
    client = _client(tmp_path, ["team-data"])

    assert client.get("/api/template-sources").status_code == 403
    assert (
        client.post(
            "/api/template-sources", json={"name": "org", "repository": "org/repo"}
        ).status_code
        == 403
    )
    assert client.get("/api/templates").status_code == 200
