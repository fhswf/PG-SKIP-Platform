"""Validate an Authentik outpost session; never trust browser identity headers."""

from __future__ import annotations

import http.client
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from http.cookies import CookieError, SimpleCookie
from urllib.parse import urlsplit

from vision_workbench.auth.config import AuthenticationConfigurationError, _url
from vision_workbench.core.access import Principal, Role, principal_from_claims
from vision_workbench.core.config import Settings

DEFAULT_ENDPOINT = "http://authentik-server.authentik.svc.cluster.local:9000/outpost.goauthentik.io/auth/traefik"


class ForwardAuthDenied(PermissionError):
    """No valid authorized session; messages never include credentials."""


def _app_url(values: Mapping[str, str]) -> str:
    """Use a platform-injected origin or construct it from trusted template values."""
    if values.get("SKIP_APP_URL"):
        return _url(values["SKIP_APP_URL"], origin=True)
    base = urlsplit(_url(values["VISION_APP_BASE_URL"], origin=True))
    labels = [values["VISION_APP_NAME"], values["VISION_APP_NAMESPACE"]]
    if any(
        len(label) > 63 or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", label)
        for label in labels
    ):
        raise ValueError
    hostname = ".".join([*labels, base.hostname])
    if len(hostname) > 253 or any(
        len(label) > 63 or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", label)
        for label in hostname.split(".")
    ):
        raise ValueError
    port = f":{base.port}" if base.port is not None else ""
    return _url(f"{base.scheme}://{hostname}{port}", origin=True)


def _users(value: str) -> frozenset[str]:
    users = [user.strip() for user in value.split(",")] if value.strip() else []
    if len(value) > 8192 or any(
        not user or len(user) > 150 or any(c.isspace() for c in user) for user in users
    ):
        raise AuthenticationConfigurationError("Ungültige Benutzerliste.")
    return frozenset(users)


@dataclass(frozen=True)
class ForwardAuthConfig:
    app_url: str
    endpoint: str
    public_auth_url: str
    allowed_users: frozenset[str] = frozenset()
    developer_users: frozenset[str] = frozenset()

    @classmethod
    def from_env(
        cls, settings: Settings, env: Mapping[str, str] | None = None
    ) -> ForwardAuthConfig:
        values = os.environ if env is None else env
        try:
            app_url = _app_url(values)
            public_url = _url(values["VISION_AUTHENTIK_URL"], origin=True)
            endpoint = _url(
                values.get("VISION_FORWARDAUTH_URL", DEFAULT_ENDPOINT), internal=True
            )
            if urlsplit(endpoint).path != "/outpost.goauthentik.io/auth/traefik":
                raise ValueError
            return cls(
                app_url,
                endpoint,
                public_url,
                _users(values.get("VISION_ALLOWED_USERS", "")),
                _users(values.get("VISION_DEVELOPER_USERS", "")),
            )
        except (KeyError, ValueError):
            raise AuthenticationConfigurationError(
                "Authentik-Zugriff ist nicht gültig konfiguriert."
            ) from None

    @property
    def logout_url(self) -> str:
        return self.public_auth_url + "/flows/-/default/invalidation/"


@dataclass(frozen=True)
class VerifiedIdentity:
    principal: Principal
    display_name: str


def _session_cookie(headers: Mapping[str, str]) -> str:
    raw = headers.get("Cookie", "")
    if not isinstance(raw, str) or len(raw) > 32768 or "\r" in raw or "\n" in raw:
        raise ForwardAuthDenied("Ungültige Anmeldung.")
    cookies = SimpleCookie()
    try:
        cookies.load(raw)
    except CookieError:
        raise ForwardAuthDenied("Ungültige Anmeldung.") from None
    result = "; ".join(
        m.OutputString()
        for name, m in cookies.items()
        if name.startswith("authentik_proxy_")
    )
    if not result:
        raise ForwardAuthDenied("Bitte über den Plattformzugang anmelden.")
    return result


def verify_session(
    config: ForwardAuthConfig, headers: Mapping[str, str]
) -> VerifiedIdentity:
    """No redirect following, no identity cache, no browser-provided target host."""
    cookie = _session_cookie(headers)
    endpoint, app = urlsplit(config.endpoint), urlsplit(config.app_url)
    factory = (
        http.client.HTTPSConnection
        if endpoint.scheme == "https"
        else http.client.HTTPConnection
    )
    connection = factory(endpoint.hostname, endpoint.port, timeout=5)
    try:
        connection.request(
            "GET",
            endpoint.path,
            headers={
                "Cookie": cookie,
                "X-Forwarded-Host": app.hostname,
                "X-Forwarded-Proto": app.scheme,
                "X-Forwarded-Uri": "/",
                "X-Forwarded-Method": "GET",
            },
        )
        response = connection.getresponse()
        if response.status != 200:
            raise ForwardAuthDenied("Die Sitzung ist abgelaufen oder nicht berechtigt.")
        uid = response.getheader("X-authentik-uid", "")
        username = response.getheader("X-authentik-username", "")
        groups = response.getheader("X-authentik-groups", "")
        name = response.getheader("X-authentik-name", "") or username
        if (
            not uid.strip()
            or not username.strip()
            or len(uid) > 512
            or len(username) > 150
            or len(groups) > 16384
        ):
            raise ForwardAuthDenied("Authentik hat keine gültige Identität bestätigt.")
        if config.allowed_users and username not in config.allowed_users:
            raise ForwardAuthDenied(
                "Dieses Konto ist für diese Vision-App nicht freigegeben."
            )
        principal = principal_from_claims(
            {"sub": uid, "groups": groups.split("|") if groups else []},
            authenticated=True,
        )
        if username in config.developer_users:
            principal = Principal(uid, Role.DEVELOPER)
        return VerifiedIdentity(principal, name[:200])
    except (OSError, http.client.HTTPException, ValueError):
        raise ForwardAuthDenied(
            "Die Anmeldung kann gerade nicht bestätigt werden. Bitte erneut versuchen."
        ) from None
    finally:
        connection.close()
