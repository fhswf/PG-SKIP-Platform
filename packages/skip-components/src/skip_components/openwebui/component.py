from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel

from skip_core.component import Component
from skip_core.contracts import LlmProviderConnection
from skip_core.dependencies import ContractRequirement

from .config import OpenWebUIConfig


class OpenWebUI(Component[OpenWebUIConfig]):
    """OpenWebUI-Komponente der SKIP-Plattform."""

    type_name: ClassVar[str] = "open-webui"

    # Version der SKIP-Komponentenintegration,
    # nicht die Version der OpenWebUI-Anwendung.
    version: ClassVar[str] = "0.1.0"

    description: ClassVar[str] = (
        "Weboberfläche für OpenAI-kompatible LLM-Provider."
    )

    image: ClassVar[str] = (
        "ghcr.io/open-webui/open-webui"
    )

    config_model: ClassVar[type[BaseModel]] = (
        OpenWebUIConfig
    )

    requirements: ClassVar[
        tuple[ContractRequirement, ...]
    ] = (
        ContractRequirement(
            name="llm",
            interface=LlmProviderConnection,
        ),
    )

    templates: ClassVar[dict[str, str]] = {
        "kubernetes": (
            "openwebui/templates/"
            "kubernetes/resources.yaml.j2"
        ),
    }

    # Technische Eigenschaften des offiziellen Images.
    container_port: ClassVar[int] = 8080
    data_path: ClassVar[str] = "/app/backend/data"
    health_path: ClassVar[str] = "/health"