from typing import Any

from pydantic import BaseModel, Field

# Der Name wird Teil des Hostnamens (<name>.apps.<domain>): ein DNS-Label.
APPLICATION_NAME_PATTERN = r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$"


class CreateApplicationRequest(BaseModel):
    name: str = Field(min_length=1, max_length=63, pattern=APPLICATION_NAME_PATTERN)
    template_id: str
    values: dict[str, Any] = Field(default_factory=dict)
