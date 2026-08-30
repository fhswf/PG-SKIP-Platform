import json
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator

from .loader import LoadedTemplate

RGD_API_VERSION = "kro.run/v1alpha1"
RGD_KIND = "ResourceGraphDefinition"


def _load_meta_schema() -> dict[str, Any]:
    schema_file = files("skip_template.schemas").joinpath("app-template.schema.json")
    return json.loads(schema_file.read_text(encoding="utf-8"))


def _validate_resource_graph(rgd: dict[str, Any]) -> dict[str, Any]:
    if rgd.get("apiVersion") != RGD_API_VERSION or rgd.get("kind") != RGD_KIND:
        raise ValueError(
            f"spec.resources.file must contain a {RGD_API_VERSION} {RGD_KIND}"
        )
    schema = rgd.get("spec", {}).get("schema", {})
    if not isinstance(schema.get("kind"), str) or not isinstance(
        schema.get("apiVersion"), str
    ):
        raise ValueError(
            "spec.resources.file: the ResourceGraphDefinition needs "
            "spec.schema.kind and spec.schema.apiVersion"
        )
    return schema


def _validate_config_covers_rgd(
    config_schema: dict[str, Any], rgd_schema: dict[str, Any]
) -> None:
    instance_fields = set(rgd_schema.get("spec", {}))
    unknown = set(config_schema.get("properties", {})) - instance_fields
    if unknown:
        raise ValueError(
            "configuration schema defines fields the ResourceGraphDefinition "
            f"instance spec does not have: {', '.join(sorted(unknown))}"
        )


def _validate_injected_fields(
    spec: dict[str, Any], rgd_schema: dict[str, Any]
) -> None:
    instance_fields = set(rgd_schema.get("spec", {}))
    seen: set[str] = set()

    injected = [
        (f"spec.capabilities[{i}]", entry["specField"])
        for i, entry in enumerate(spec.get("capabilities", []))
    ] + [
        (f"spec.provisioning.tokenSecrets[{i}]", entry["specField"])
        for i, entry in enumerate(
            spec.get("provisioning", {}).get("tokenSecrets", [])
        )
    ]
    for origin, field in injected:
        if field not in instance_fields:
            raise ValueError(
                f"{origin}: specField '{field}' does not exist in the "
                "ResourceGraphDefinition instance spec"
            )
        if field in seen:
            raise ValueError(f"{origin}: specField '{field}' is injected twice")
        seen.add(field)


def validate_template(template: LoadedTemplate) -> None:
    meta_schema = _load_meta_schema()
    Draft202012Validator.check_schema(meta_schema)
    Draft202012Validator(meta_schema).validate(template.document)

    for field in ("description", "logo"):
        value = template.spec.get(field)
        if value and "file" in value:
            template.resolve_file(value["file"], f"spec.{field}")

    config_schema = template.config_schema()
    Draft202012Validator.check_schema(config_schema)

    rgd_schema = _validate_resource_graph(template.resource_graph())
    _validate_config_covers_rgd(config_schema, rgd_schema)
    _validate_injected_fields(template.spec, rgd_schema)


def validate_config(template: LoadedTemplate, config: dict[str, Any]) -> None:
    Draft202012Validator(template.config_schema()).validate(config)
