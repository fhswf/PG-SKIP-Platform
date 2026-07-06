from __future__ import annotations

from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
)


class OpenWebUIResources(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
    )

    cpu_request: str = "250m"
    cpu_limit: str = "1"

    memory_request: str = "512Mi"
    memory_limit: str = "2Gi"


class OpenWebUIStorage(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
    )

    enabled: bool = True
    size: str = "2Gi"


class OpenWebUIConfig(BaseModel):
    """Benutzer- und komponentenspezifische OpenWebUI-Konfiguration."""

    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
    )

    # Absichtlich kein Default wie "main":
    # Die Plattform soll eine konkrete Version verlangen.
    image_tag: str = Field(
        min_length=1,
        description="OpenWebUI-Image-Tag.",
    )

    replicas: int = Field(
        default=1,
        ge=1,
    )

    webui_name: str = Field(
        default="Open WebUI",
        min_length=1,
    )

    public_url: AnyHttpUrl | None = None

    enable_signup: bool = False

    # Bei einer deklarativ verwalteten Plattform sollen
    # Umgebungsvariablen die maßgebliche Konfiguration bleiben.
    enable_persistent_config: bool = False

    storage: OpenWebUIStorage = Field(
        default_factory=OpenWebUIStorage,
    )

    resources: OpenWebUIResources = Field(
        default_factory=OpenWebUIResources,
    )
