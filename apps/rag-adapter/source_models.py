from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, SecretStr


class WebsiteSourceRequest(BaseModel):
    url: HttpUrl
    refresh_interval_minutes: int = Field(
        default=0,
        ge=0,
        le=525600,
    )


class PostgresSourceRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    host: str = Field(min_length=1, max_length=253)
    port: int = Field(default=5432, ge=1, le=65535)
    database: str = Field(min_length=1, max_length=128)
    username: str = Field(min_length=1, max_length=128)
    password: SecretStr
    schema_name: str = Field(default="public", max_length=128)
    table_name: str = Field(min_length=1, max_length=128)


class RestSourceRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    url: HttpUrl
    method: Literal["GET"] = "GET"
    bearer_token: SecretStr | None = None
