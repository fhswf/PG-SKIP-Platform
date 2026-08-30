from typing import Any

from .loader import LoadedTemplate

CATALOG_API_VERSION = "platform.skip.de/v1alpha1"


def render_catalog(template: LoadedTemplate) -> dict[str, Any]:
    metadata = template.metadata
    spec = template.spec
    rgd_schema = template.resource_graph()["spec"]["schema"]

    catalog_spec: dict[str, Any] = {
        "displayName": metadata["displayName"],
        "version": metadata["templateVersion"],
        "author": metadata["author"]["name"],
        "templateRef": {
            "apiVersion": f"kro.run/{rgd_schema['apiVersion']}",
            "kind": rgd_schema["kind"],
        },
    }

    if summary := metadata.get("summary"):
        catalog_spec["summary"] = summary
    if categories := metadata.get("categories"):
        catalog_spec["category"] = categories[0]
    if tags := metadata.get("tags"):
        catalog_spec["tags"] = tags
    if description := template.description_text():
        catalog_spec["description"] = description
    if logo_svg := template.logo_svg():
        catalog_spec["icon"] = {"svg": logo_svg}
    if capabilities := spec.get("capabilities"):
        catalog_spec["capabilities"] = capabilities
    if form_hints := spec.get("formHints"):
        catalog_spec["formHints"] = form_hints
    if provisioning := spec.get("provisioning"):
        catalog_spec["provisioning"] = provisioning

    return {
        "apiVersion": CATALOG_API_VERSION,
        "kind": "AppTemplate",
        "metadata": {"name": template.name},
        "spec": catalog_spec,
    }


def render_manifests(template: LoadedTemplate) -> list[dict[str, Any]]:
    return [template.resource_graph(), render_catalog(template)]
