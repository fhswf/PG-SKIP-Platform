import logging
import os
from typing import Any

import requests

DEFAULT_URL = "http://skip-qdrant.skip-infra.svc.cluster.local:6333"
HTTP_TIMEOUT_SECONDS = 15

logger = logging.getLogger(__name__)


class QdrantError(RuntimeError):
    """Qdrant hat mit einem Fehler oder einer unbrauchbaren Antwort geantwortet."""


class QdrantClient:
    """Schlanker Wrapper um die Collection-API von Qdrant (Master-Key)."""

    def __init__(
        self,
        url: str,
        api_key: str,
        timeout_seconds: int = HTTP_TIMEOUT_SECONDS,
    ) -> None:
        self.url = url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout_seconds

        self.session = requests.Session()
        self.session.headers.update(
            {"api-key": api_key, "Content-Type": "application/json"}
        )

    @classmethod
    def from_env(cls) -> "QdrantClient":
        """Erzeugt einen Client aus QDRANT_URL / QDRANT_API_KEY."""
        api_key = os.environ.get("QDRANT_API_KEY")

        if not api_key:
            raise QdrantError("QDRANT_API_KEY environment variable is not set")

        return cls(url=os.environ.get("QDRANT_URL", DEFAULT_URL), api_key=api_key)

    def check_connection(self) -> None:
        """Prüft, ob Qdrant erreichbar ist und den Master-Key akzeptiert.

        GET /collections
        """
        self.list_collections()

    def list_collections(self) -> list[str]:
        """Liefert die Namen aller Collections.

        GET /collections
        """
        response = self.session.get(f"{self.url}/collections", timeout=self.timeout)

        self._raise_for_status(response)

        collections = self._result(response).get("collections") or []

        return [item["name"] for item in collections]

    def get_collection(self, name: str) -> dict[str, Any] | None:
        """Liefert die Collection-Info oder None, falls sie nicht existiert.

        GET /collections/{name}
        """
        response = self.session.get(
            f"{self.url}/collections/{name}", timeout=self.timeout
        )

        if response.status_code == 404:
            return None

        self._raise_for_status(response)

        return self._result(response)

    def create_collection(self, name: str, *, size: int, distance: str) -> None:
        """Legt eine Collection mit einem unbenannten Vektor an.

        PUT /collections/{name}
        """
        response = self.session.put(
            f"{self.url}/collections/{name}",
            json={"vectors": {"size": size, "distance": distance}},
            timeout=self.timeout,
        )

        self._raise_for_status(response)

    def delete_collection(self, name: str) -> None:
        """Löscht eine Collection; eine unbekannte Collection ist kein Fehler.

        DELETE /collections/{name}
        """
        response = self.session.delete(
            f"{self.url}/collections/{name}", timeout=self.timeout
        )

        if response.status_code == 404:
            return

        self._raise_for_status(response)

    @staticmethod
    def _result(response: requests.Response) -> dict[str, Any]:
        result = response.json().get("result")

        if not isinstance(result, dict):
            raise QdrantError("Qdrant response contained no 'result' object")

        return result

    @staticmethod
    def _raise_for_status(response: requests.Response) -> None:
        try:
            response.raise_for_status()
        except requests.HTTPError as e:
            body = response.text[:2000]

            raise QdrantError(
                f"Qdrant returned HTTP {response.status_code}: {body}"
            ) from e
