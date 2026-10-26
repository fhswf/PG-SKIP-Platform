"""Generate native Streamlit OIDC configuration from injected secrets."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import secrets
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from filelock import FileLock

from vision_workbench.core.config import AuthenticationMode, Settings


class AuthenticationConfigurationError(ValueError):
    """A safe message that never includes credential values."""


def _url(value: str, *, origin: bool = False, internal: bool = False) -> str:
    try:
        parsed = urlsplit(value)
        valid = (
            parsed.scheme in {"https", "http"}
            and parsed.hostname
            and not parsed.username
            and not parsed.password
            and not parsed.query
            and not parsed.fragment
            and not any(char.isspace() for char in value)
            and (not origin or parsed.path in {"", "/"})
        )
        _ = parsed.port
        if not valid:
            raise ValueError
    except ValueError:
        raise AuthenticationConfigurationError(
            "Ungültige OIDC- oder App-Adresse."
        ) from None
    hostname = parsed.hostname.lower()
    local = hostname == "localhost" or hostname.endswith(".localhost")
    try:
        local = local or ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        pass
    cluster = internal and hostname.endswith(".svc.cluster.local")
    if parsed.scheme == "http" and not (local or cluster):
        raise AuthenticationConfigurationError(
            "Öffentliche App- und Authentik-Adressen benötigen HTTPS. "
            "HTTP ist nur für localhost und interne Cluster-Prüfendpunkte erlaubt."
        )
    return value.rstrip("/")


def prepare_authentication(settings: Settings) -> Path | None:
    """Called before Streamlit starts; only the cookie key persists on the PVC."""
    if settings.auth_mode is AuthenticationMode.DEMO:
        return None
    if settings.auth_mode is AuthenticationMode.FORWARDAUTH:
        from vision_workbench.auth.forward_auth import ForwardAuthConfig

        ForwardAuthConfig.from_env(settings)
        return None
    try:
        issuer = os.environ.get("OIDC_ISSUER", "").strip()
        if issuer:
            endpoint = _url(issuer.rstrip("/") + "/.well-known/openid-configuration")
            redirect_uri = _url(os.environ["OIDC_REDIRECT_URI"])
            if not redirect_uri.endswith("/oauth2callback"):
                raise ValueError
            app_url = _url(redirect_uri.removesuffix("/oauth2callback"), origin=True)
            client = {
                "client_id": os.environ["OIDC_CLIENT_ID"],
                "client_secret": os.environ["OIDC_CLIENT_SECRET"],
            }
        else:
            endpoint = _url(os.environ["VISION_OIDC_DISCOVERY_URL"])
            app_url = _url(os.environ["SKIP_APP_URL"], origin=True)
            client = json.loads(os.environ["VISION_OIDC_CLIENT_CONFIG"])
        if not isinstance(client, dict) or set(client) != {
            "client_id",
            "client_secret",
        }:
            raise ValueError
        if not all(
            isinstance(value, str) and value.strip() and len(value) <= 8192
            for value in client.values()
        ):
            raise ValueError
    except AuthenticationConfigurationError:
        raise
    except (KeyError, ValueError, TypeError):
        raise AuthenticationConfigurationError(
            "OIDC-Konfiguration fehlt oder ist ungültig."
        ) from None
    auth_dir = settings.data_dir / ".auth"
    if auth_dir.is_symlink():
        raise AuthenticationConfigurationError("Ungültiger Auth-Speicher.")
    auth_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    cookie_path = auth_dir / "cookie-secret"
    with FileLock(str(auth_dir / ".lock"), timeout=10):
        if cookie_path.is_symlink():
            raise AuthenticationConfigurationError("Ungültiger Auth-Speicher.")
        if not cookie_path.exists():
            descriptor = os.open(
                cookie_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
            )
            with os.fdopen(descriptor, "w", encoding="utf-8") as target:
                target.write(secrets.token_urlsafe(64))
        cookie = cookie_path.read_text(encoding="utf-8")
        if not re.fullmatch(r"[A-Za-z0-9_-]{86}", cookie):
            raise AuthenticationConfigurationError("Ungültiger Cookie-Schlüssel.")
    config = {
        "redirect_uri": app_url + "/oauth2callback",
        "cookie_secret": cookie,
        "server_metadata_url": endpoint,
        **client,
    }
    # A private ephemeral directory avoids writing the client secret to persistent storage.
    runtime_dir = Path(tempfile.mkdtemp(prefix="vision-auth-"))
    path = runtime_dir / "secrets.toml"
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as target:
        target.write("[auth]\n")
        # Authentik requires an ID-token hint for a verified post-logout redirect.
        # Access token is used only server-side for fresh role checks at UserInfo.
        target.write('expose_tokens = ["id", "access"]\n')
        for key, value in config.items():
            target.write(f"{key} = {json.dumps(value, ensure_ascii=False)}\n")
        target.write(
            'client_kwargs = { scope = "openid profile email roles", code_challenge_method = "S256" }\n'
        )
    return path
