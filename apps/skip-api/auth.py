import os
from typing import Any

import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt.exceptions import InvalidTokenError, PyJWKClientError
from jwt.jwks_client import PyJWKClient
from pydantic import BaseModel, Field

# Konfiguration über Umgebungsvariablen
OIDC_ISSUER_URL = os.environ.get("OIDC_ISSUER_URL", "").strip()
OIDC_CLIENT_ID = os.environ.get("OIDC_CLIENT_ID", "").strip()
OIDC_JWKS_URL = os.environ.get("OIDC_JWKS_URL", "").strip()
SKIP_ENV = os.environ.get("SKIP_ENV", "local").strip()

# Im lokalen Dev-Modus Fallback auf X-User Header erlauben
ALLOW_DEV_FALLBACK = SKIP_ENV == "local" or not OIDC_ISSUER_URL


class AuthenticatedUser(BaseModel):
    """Repräsentiert einen erfolgreich verifizierten Benutzer."""

    username: str
    email: str | None = None
    groups: list[str] = Field(default_factory=list)
    sub: str | None = None
    raw_claims: dict[str, Any] = Field(default_factory=dict)

    def __str__(self) -> str:
        return self.username


# PyJWT JWK-Client für automatisches Abrufen und Cachen der Public Keys
_jwks_client: PyJWKClient | None = None


def get_jwks_client() -> PyJWKClient:
    global _jwks_client
    if _jwks_client is None:
        if OIDC_JWKS_URL:
            jwks_url = OIDC_JWKS_URL
        elif "KUBERNETES_SERVICE_HOST" in os.environ and "auth.localhost" in OIDC_ISSUER_URL:
            # Cluster-interner Zugriff: Pods erreichen Authentik direkt über Cluster-DNS
            path = (
                OIDC_ISSUER_URL.split("auth.localhost:8080")[-1]
                if "auth.localhost:8080" in OIDC_ISSUER_URL
                else OIDC_ISSUER_URL.split("auth.localhost")[-1]
            )
            jwks_url = f"http://authentik-server:9000{path.rstrip('/')}/jwks/"
        elif OIDC_ISSUER_URL:
            jwks_url = f"{OIDC_ISSUER_URL.rstrip('/')}/jwks/"
        else:
            jwks_url = "http://authentik-server:9000/application/o/skip-platform/jwks/"

        _jwks_client = PyJWKClient(jwks_url, cache_jwk_set=True, lifespan=3600)
    return _jwks_client


def verify_jwt_token(token: str) -> AuthenticatedUser:
    """Validiert das übergebene Bearer JWT-Token gegen Authentik."""
    try:
        jwks_client = get_jwks_client()
        signing_key = jwks_client.get_signing_key_from_jwt(token)

        # Signatur wird asymmetrisch über den JWKS Public Key von Authentik validiert.
        # Da der Issuer je nach Aufruf (auth.localhost:8080 vs authentik-server:9000) variieren kann,
        # prüfen wir die Gültigkeit primär über die RS256-Signatur und Token-Ablaufzeit (exp).
        decode_options: dict[str, Any] = {
            "verify_signature": True,
            "verify_exp": True,
            "verify_aud": False,
            "verify_iss": False,
        }
        decode_kwargs: dict[str, Any] = {"algorithms": ["RS256"]}

        payload = jwt.decode(
            token,
            signing_key.key,
            options=decode_options,
            **decode_kwargs,
        )

        # Benutzername aus Standard-OIDC-Claims ermitteln
        username = (
            payload.get("preferred_username")
            or payload.get("username")
            or payload.get("email")
            or payload.get("sub")
            or "unknown"
        )
        email = payload.get("email")
        groups = payload.get("groups", [])
        if isinstance(groups, str):
            groups = [groups]

        return AuthenticatedUser(
            username=username,
            email=email,
            groups=groups,
            sub=payload.get("sub"),
            raw_claims=payload,
        )

    except (InvalidTokenError, PyJWKClientError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Ungültiges Authentifizierungs-Token: {str(exc)}",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Token-Validierung fehlgeschlagen: {str(exc)}",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


security_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security_scheme),
    x_user: str | None = Header(default=None),
) -> AuthenticatedUser:
    """
    FastAPI Dependency:
    1. Prüft Authorization: Bearer <Token> und validiert JWT via PyJWT.
    2. Fallback: Falls kein Token da ist, im Dev-Modus X-User Header akzeptieren.
    """
    # 1. Bearer Token vorhanden? -> Validieren
    if credentials and credentials.credentials:
        return verify_jwt_token(credentials.credentials)

    # 2. Lokaler Dev-Fallback mit Header X-User
    if x_user and ALLOW_DEV_FALLBACK:
        return AuthenticatedUser(
            username=x_user,
            email=f"{x_user}@fh-swf.de",
            groups=["team-data", "skip-admins"],
            sub=f"dev-user-{x_user}",
            raw_claims={"dev_mode": True},
        )

    # 3. Keine gültigen Credentials
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentifizierung erforderlich. Bitte Bearer Token oder X-User Header übergeben.",
        headers={"WWW-Authenticate": "Bearer"},
    )
