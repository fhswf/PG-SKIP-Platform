"""Runtime settings; credentials are deliberately not part of this object."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class AuthenticationMode(StrEnum):
    DEMO = "demo"
    OIDC = "oidc"
    FORWARDAUTH = "forwardauth"


@dataclass(frozen=True)
class Settings:
    """Non-secret deployment settings read at app startup and Streamlit entry."""

    data_dir: Path = Path("/data")
    auth_mode: AuthenticationMode = AuthenticationMode.OIDC

    def __post_init__(self) -> None:
        object.__setattr__(self, "data_dir", Path(self.data_dir).expanduser().resolve())
        object.__setattr__(self, "auth_mode", AuthenticationMode(self.auth_mode))

    @property
    def database_path(self) -> Path:
        """Locate the SQLite index on the configured persistent data volume."""
        return self.data_dir / "vision.db"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        """Use the explicit deployment mode; legacy bypass flags remain invalid."""
        values = os.environ if env is None else env
        raw_bypass = values.get("VISION_DEV_AUTH_BYPASS", "0")
        if raw_bypass != "0":
            raise ValueError("Zugriff ohne Authentik-Anmeldung wird nicht unterstützt.")
        raw_path = values.get("VISION_DATA_DIR", "/data")
        if not raw_path.strip():
            raise ValueError("VISION_DATA_DIR darf nicht leer sein.")
        return cls(
            data_dir=Path(raw_path),
            auth_mode=AuthenticationMode(values.get("VISION_AUTH_MODE", "oidc")),
        )
