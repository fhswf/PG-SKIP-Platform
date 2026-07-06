from collections.abc import Sequence
from typing import runtime_checkable, Protocol

from pydantic import BaseModel, Field


class SecretRef(BaseModel):
    """
    Record welcher ein Secret repräsentiert. Secrets sollen zwar als Abhängigkeit definiert werden können
    aber niemals fest in einem Provider oder Component gespeichert werden. Secrets sollen erst beim Deployment
    injiziert werden.
    """

    name: str
    key: str = "sk-dev-key"


class LlmModel(BaseModel):
    """LLM Modell mit Name und Id"""

    id: str
    display_name: str | None = None


class LLMProviderEndpoint(BaseModel):
    """
    Definiert einen LLM Endpunkt in der Platform. In unserem Fall die Konfiguration um sich mit dem LiteLLM Gateway
    zu verbinden.
    """

    scheme: str = "http"
    host: str
    port: int = Field(ge=1, le=65535)
    path: str = "/v1"
    credentials: SecretRef | None = None

    @property
    def base_url(self):
        path = self.path

        if path and path.startswith("/"):
            path = f"/{path}"

        return f"{self.scheme}://{self.host}:{self.port}{path}"


@runtime_checkable
class LlmProviderConnection(Protocol):
    """
    LLM Anbieter Verbindungsinterface. Wird als Teil des LLM Providers dann in eine Komponente beim Rendern injiziert.
    """

    @property
    def endpoint(self) -> LLMProviderEndpoint: ...


@runtime_checkable
class LlmModelCatalog(Protocol):
    """
    Ebenfalls nur ein Vertragsinterface
    """

    async def get_chat_models(self) -> Sequence[LlmModel]: ...
    async def get_embedding_models(self) -> Sequence[LlmModel]: ...


@runtime_checkable
class LlmProvider(LlmProviderConnection, LlmModelCatalog, Protocol):
    """Die Komposition zusammen als LlmProvider"""

    pass
