from typing import Any

from pydantic import BaseModel


class ConfigurationRequest(BaseModel):
    values: dict[str, Any]
