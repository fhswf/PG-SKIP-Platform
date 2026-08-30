from pathlib import Path
from types import SimpleNamespace

from deploy.dtos import DeployRequest
from deploy.service import KubernetesDeployService
from templates.service import FileSystemTemplateService


TEMPLATES = Path(__file__).resolve().parents[3] / "templates"


class CustomObjects:
    def __init__(self) -> None:
        self.created: list[tuple[dict, str | None]] = []

    def create_namespaced_custom_object(
        self, group, version, namespace, plural, body, dry_run=None
    ):
        self.created.append((body, dry_run))
        result = dict(body)
        result["metadata"] = dict(body["metadata"], uid="test-uid")
        return result


def test_deploy_renders_filesystem_template_application() -> None:
    objects = CustomObjects()
    crd = SimpleNamespace(
        spec=SimpleNamespace(
            group="kro.run",
            names=SimpleNamespace(kind="Application", plural="applications"),
            versions=[SimpleNamespace(name="v1alpha1", served=True)],
        )
    )
    extensions = SimpleNamespace(
        list_custom_resource_definition=lambda: SimpleNamespace(items=[crd])
    )
    service = KubernetesDeployService(
        template_service=FileSystemTemplateService(TEMPLATES),
        allowed_namespaces={"team-data"},
        custom_objects=lambda: objects,
        extensions=lambda: extensions,
    )

    result = service.deploy(
        DeployRequest(
            template="jupyter-notebook",
            name="my-notebook",
            namespace="team-data",
            values={
                "variant": "scipy",
                "cpu": "2",
                "memory": "4Gi",
                "storageSize": "10Gi",
            },
        ),
        "developer@skip.de",
    )

    assert result.name == "my-notebook"
    manifest, dry_run = objects.created[0]
    assert dry_run == "All"
    assert manifest["kind"] == "Application"
    assert manifest["spec"]["image"] == "quay.io/jupyter/scipy-notebook"
    assert manifest["spec"]["resources"]["limits"]["cpu"] == "2"
    assert manifest["metadata"]["labels"]["platform.skip.de/template"] == (
        "jupyter-notebook"
    )


def test_deploy_renders_marimo_as_generic_application() -> None:
    objects = CustomObjects()
    crd = SimpleNamespace(
        spec=SimpleNamespace(
            group="kro.run",
            names=SimpleNamespace(kind="Application", plural="applications"),
            versions=[SimpleNamespace(name="v1alpha1", served=True)],
        )
    )
    extensions = SimpleNamespace(
        list_custom_resource_definition=lambda: SimpleNamespace(items=[crd])
    )
    service = KubernetesDeployService(
        template_service=FileSystemTemplateService(TEMPLATES),
        allowed_namespaces={"team-data"},
        custom_objects=lambda: objects,
        extensions=lambda: extensions,
    )

    service.deploy(
        DeployRequest(
            template="marimo",
            name="my-marimo",
            namespace="team-data",
            values={"cpu": "1", "memory": "2Gi", "storageSize": "5Gi"},
        ),
        "developer@skip.de",
    )

    manifest, _ = objects.created[0]
    assert manifest["kind"] == "Application"
    assert manifest["spec"] == {
        "image": "marimo:0.1.0",
        "port": 2718,
        "resources": {
            "requests": {"cpu": "1", "memory": "2Gi"},
            "limits": {"cpu": "1", "memory": "2Gi"},
        },
        "storage": {"size": "5Gi", "mountPath": "/home/marimo/work"},
    }
