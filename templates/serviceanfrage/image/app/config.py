from dataclasses import dataclass
from pathlib import Path
import os


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    database_path: Path
    max_upload_bytes: int
    default_user: str
    litellm_base_url: str
    litellm_api_key: str
    litellm_model: str
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_starttls: bool = True
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "service@skip.local"


def load_settings() -> Settings:
    data_dir = Path(os.getenv("DATA_DIR", "/data")).resolve()
    return Settings(
        data_dir=data_dir,
        database_path=Path(os.getenv("DATABASE_PATH", data_dir / "serviceanfrage.db")),
        max_upload_bytes=int(os.getenv("MAX_UPLOAD_BYTES", str(25 * 1024 * 1024))),
        default_user=os.getenv("DEFAULT_USER", "developer@skip.de"),
        litellm_base_url=os.getenv("LITELLM_BASE_URL", "http://litellm.platform-system.svc.cluster.local:4000").rstrip("/"),
        litellm_api_key=os.getenv("LITELLM_API_KEY", ""),
        litellm_model=os.getenv("LITELLM_MODEL", "chat-model"),
        smtp_host="" if os.getenv("SMTP_HOST", "").lower() in {"", "disabled", "off"} else os.getenv("SMTP_HOST", ""),
        smtp_port=int(os.getenv("SMTP_PORT", "587")),
        smtp_starttls=os.getenv("SMTP_STARTTLS", "true").lower() in {"1", "true", "yes"},
        smtp_username=os.getenv("SMTP_USERNAME", ""),
        smtp_password=os.getenv("SMTP_PASSWORD", ""),
        smtp_from=os.getenv("SMTP_FROM", "service@skip.local"),
    )
