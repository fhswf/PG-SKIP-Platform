"""Revalidate the OIDC session and app roles using the provider's UserInfo API."""

import json
import math
import time
from collections.abc import Mapping
from functools import lru_cache
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from vision_workbench.auth.config import _url
from vision_workbench.core.access import Principal, principal_from_claims


def _read_json(request: Request) -> dict:
    try:
        with urlopen(request, timeout=5) as response:
            payload = response.read(65537)
        if len(payload) > 65536:
            raise ValueError
        value = json.loads(payload)
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (HTTPError, URLError, OSError, ValueError) as exc:
        raise PermissionError(
            "Die Authentik-Sitzung konnte nicht bestätigt werden."
        ) from exc


@lru_cache(maxsize=8)
def _userinfo_endpoint(metadata_url: str) -> str:
    metadata_url = _url(metadata_url)
    metadata = _read_json(Request(metadata_url, headers={"Accept": "application/json"}))
    endpoint = metadata.get("userinfo_endpoint", "")
    _url(endpoint)
    # Never send the access token to a different origin from the configured provider.
    if urlsplit(endpoint)[:2] != urlsplit(metadata_url)[:2]:
        raise PermissionError("Ungültiger Authentik-UserInfo-Endpunkt.")
    return endpoint


def require_current_session(claims: Mapping, *, now: float | None = None) -> None:
    expiry = claims.get("exp")
    if (
        isinstance(expiry, bool)
        or not isinstance(expiry, (int, float))
        or not math.isfinite(expiry)
        or expiry <= (time.time() if now is None else now)
    ):
        raise PermissionError("Die Anmeldung ist abgelaufen. Bitte erneut anmelden.")


def verified_principal(
    claims: Mapping, access_token: str, metadata_url: str
) -> Principal:
    """Streamlit validates the login token; UserInfo supplies current app roles."""
    require_current_session(claims)
    if not isinstance(access_token, str) or not access_token:
        raise PermissionError("Kein Zugriffstoken für die Sitzungsprüfung vorhanden.")
    current = _read_json(
        Request(
            _userinfo_endpoint(metadata_url),
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
        )
    )
    if not claims.get("sub") or current.get("sub") != claims["sub"]:
        raise PermissionError("Die bestätigte Benutzeridentität stimmt nicht überein.")
    return principal_from_claims(current, authenticated=True, require_app_role=True)
