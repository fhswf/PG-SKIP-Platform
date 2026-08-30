import json
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from .loader import load_document

CATALOG_API_VERSION = "platform.skip.de/v1alpha1"


@dataclass
class LoadedCapability:
    root: Path
    document: dict[str, Any]

    @property
    def metadata(self) -> dict[str, Any]:
        return self.document["metadata"]

    @property
    def spec(self) -> dict[str, Any]:
        return self.document["spec"]

    @property
    def name(self) -> str:
        return self.metadata["name"]


def load_capability(path: str | Path) -> LoadedCapability:
    root, document = load_document(path, "capability.yaml", "Capability")
    return LoadedCapability(root=root, document=document)


def _load_meta_schema() -> dict[str, Any]:
    schema_file = files("skip_template.schemas").joinpath("capability.schema.json")
    return json.loads(schema_file.read_text(encoding="utf-8"))


def validate_capability(capability: LoadedCapability) -> None:
    meta_schema = _load_meta_schema()
    Draft202012Validator.check_schema(meta_schema)
    Draft202012Validator(meta_schema).validate(capability.document)


def render_capability(capability: LoadedCapability) -> dict[str, Any]:
    metadata = capability.metadata
    spec: dict[str, Any] = {
        "displayName": metadata["displayName"],
        "provides": capability.spec["provides"],
        "binding": capability.spec["binding"],
    }
    if summary := metadata.get("summary"):
        spec["summary"] = summary

    return {
        "apiVersion": CATALOG_API_VERSION,
        "kind": "Capability",
        "metadata": {"name": capability.name},
        "spec": spec,
    }
