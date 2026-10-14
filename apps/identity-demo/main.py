import base64
import json
import logging
import os
import secrets
import urllib.parse
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

logger = logging.getLogger("identity-demo")
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Identity Demo App", version="1.0.0")

SESSION_SECRET = os.environ.get("SESSION_SECRET", secrets.token_hex(32))
app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET,
    session_cookie="identity_demo_session",
    max_age=14 * 24 * 3600,
)

TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")
templates = Jinja2Templates(directory=TEMPLATES_DIR)

OIDC_ISSUER = os.environ.get("OIDC_ISSUER", "").strip()
OIDC_CLIENT_ID = os.environ.get("OIDC_CLIENT_ID", "").strip()
OIDC_CLIENT_SECRET = os.environ.get("OIDC_CLIENT_SECRET", "").strip()
OIDC_REDIRECT_URI = os.environ.get("OIDC_REDIRECT_URI", "").strip()
DEBUG_MODE = os.environ.get("DEBUG_MODE", "true").lower() in ("true", "1", "yes")

_oidc_endpoints_cache: dict[str, str] = {}


def _decode_jwt_payload(token: str) -> dict[str, Any]:
    """Decodes JWT payload without cryptographic verification (used after direct TLS backchannel fetch)."""
    parts = token.split(".")
    if len(parts) < 2:
        return {}
    payload_b64 = parts[1]
    padding = len(payload_b64) % 4
    if padding > 0:
        payload_b64 += "=" * (4 - padding)
    try:
        decoded_bytes = base64.urlsafe_b64decode(payload_b64)
        return json.loads(decoded_bytes.decode("utf-8"))
    except Exception as e:
        logger.warning(f"Failed to decode JWT payload: {e}")
        return {}


async def get_oidc_endpoints() -> dict[str, str]:
    global _oidc_endpoints_cache
    if _oidc_endpoints_cache:
        return _oidc_endpoints_cache

    if not OIDC_ISSUER:
        return {}

    issuer = OIDC_ISSUER.rstrip("/")
    discovery_url = f"{issuer}/.well-known/openid-configuration"

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(discovery_url)
            if resp.status_code == 200:
                data = resp.json()
                _oidc_endpoints_cache = {
                    "authorization": data.get("authorization_endpoint", f"{issuer}/authorize/"),
                    "token": data.get("token_endpoint", f"{issuer}/token/"),
                    "userinfo": data.get("userinfo_endpoint", f"{issuer}/userinfo/"),
                    "end_session": data.get("end_session_endpoint", f"{issuer}/end-session/"),
                }
                return _oidc_endpoints_cache
    except Exception as e:
        logger.warning(f"OIDC discovery at {discovery_url} failed: {e}")

    _oidc_endpoints_cache = {
        "authorization": f"{issuer}/authorize/",
        "token": f"{issuer}/token/",
        "userinfo": f"{issuer}/userinfo/",
        "end_session": f"{issuer}/end-session/",
    }
    return _oidc_endpoints_cache


def get_redirect_uri(request: Request) -> str:
    if OIDC_REDIRECT_URI:
        return OIDC_REDIRECT_URI
    base = str(request.base_url).rstrip("/")
    return f"{base}/auth/callback"


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> Response:
    user = request.session.get("user")
    if not user:
        if OIDC_ISSUER and OIDC_CLIENT_ID:
            return RedirectResponse(url="/login")
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "user": None,
                "oidc_configured": bool(OIDC_ISSUER and OIDC_CLIENT_ID),
                "debug_mode": DEBUG_MODE,
                "issuer": OIDC_ISSUER,
                "client_id": OIDC_CLIENT_ID,
            },
        )

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "user": user,
            "oidc_configured": bool(OIDC_ISSUER and OIDC_CLIENT_ID),
            "debug_mode": DEBUG_MODE,
            "issuer": OIDC_ISSUER,
            "client_id": OIDC_CLIENT_ID,
        },
    )


@app.get("/login")
async def login(request: Request, mock_role: str | None = None) -> Response:
    if mock_role and (not OIDC_ISSUER or not OIDC_CLIENT_ID):
        # Demo / mock mode for local testing without Authentik instance
        request.session["user"] = {
            "sub": "mock-user-123",
            "username": f"mock.{mock_role}",
            "email": f"{mock_role}@example.local",
            "role": mock_role,
            "roles": [mock_role],
            "claims": {
                "sub": "mock-user-123",
                "preferred_username": f"mock.{mock_role}",
                "email": f"{mock_role}@example.local",
                "roles": [mock_role],
                "mock": True,
            },
        }
        return RedirectResponse(url="/")

    if not OIDC_ISSUER or not OIDC_CLIENT_ID:
        return RedirectResponse(url="/")

    endpoints = await get_oidc_endpoints()
    auth_endpoint = endpoints.get("authorization", "")
    state = secrets.token_urlsafe(16)
    request.session["oauth_state"] = state

    redirect_uri = get_redirect_uri(request)
    params = {
        "response_type": "code",
        "client_id": OIDC_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "scope": "openid profile email roles",
        "state": state,
    }
    url = f"{auth_endpoint}?{urllib.parse.urlencode(params)}"
    return RedirectResponse(url=url)


@app.get("/auth/callback")
async def auth_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> Response:
    if error:
        return HTMLResponse(f"<h3>OIDC Error: {error}</h3><p><a href='/'>Zurück</a></p>", status_code=400)

    if not code:
        return HTMLResponse("<h3>Fehler: Kein Autorisierungs-Code übergeben</h3>", status_code=400)

    expected_state = request.session.get("oauth_state")
    if not expected_state or state != expected_state:
        logger.warning(f"OAuth state mismatch: received={state}, expected={expected_state}")

    endpoints = await get_oidc_endpoints()
    token_endpoint = endpoints.get("token", "")
    redirect_uri = get_redirect_uri(request)

    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": OIDC_CLIENT_ID,
        "client_secret": OIDC_CLIENT_SECRET,
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                token_endpoint,
                data=data,
                headers={"Accept": "application/json"},
            )
            if resp.status_code != 200:
                logger.error(f"Token exchange failed: {resp.status_code} - {resp.text}")
                return HTMLResponse(
                    f"<h3>Token-Austausch fehlgeschlagen ({resp.status_code})</h3><pre>{resp.text}</pre>",
                    status_code=502,
                )
            token_data = resp.json()
    except Exception as e:
        logger.exception("Failed to connect to token endpoint")
        return HTMLResponse(f"<h3>Verbindungsfehler zu Authentik:</h3><pre>{e}</pre>", status_code=502)

    id_token = token_data.get("id_token", "")
    claims = _decode_jwt_payload(id_token) if id_token else {}

    # Optionally fetch userinfo for any additional claims
    access_token = token_data.get("access_token")
    if access_token and endpoints.get("userinfo"):
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                ui_resp = await client.get(
                    endpoints["userinfo"],
                    headers={"Authorization": f"Bearer {access_token}"},
                )
                if ui_resp.status_code == 200:
                    claims.update(ui_resp.json())
        except Exception as e:
            logger.warning(f"Userinfo endpoint fetch failed: {e}")

    # Determine role from claims:
    # 1. 'roles' claim (list)
    # 2. 'entitlements' claim (list)
    # 3. fallback to 'viewer'
    roles_claim = claims.get("roles") or claims.get("entitlements") or []
    if isinstance(roles_claim, str):
        roles_claim = [roles_claim]
    roles: list[str] = [str(r) for r in roles_claim]

    # Primary role is the first assigned role, or viewer
    primary_role = roles[0] if roles else "viewer"

    username = claims.get("preferred_username") or claims.get("name") or claims.get("sub", "Unbekannt")
    email = claims.get("email", "")

    request.session["user"] = {
        "sub": claims.get("sub", ""),
        "username": username,
        "email": email,
        "role": primary_role,
        "roles": roles,
        "claims": claims,
    }
    return RedirectResponse(url="/")


@app.get("/logout")
async def logout(request: Request) -> Response:
    request.session.clear()
    endpoints = await get_oidc_endpoints()
    end_session = endpoints.get("end_session")
    if end_session and OIDC_ISSUER:
        base = str(request.base_url).rstrip("/")
        params = {"post_logout_redirect_uri": base}
        return RedirectResponse(url=f"{end_session}?{urllib.parse.urlencode(params)}")
    return RedirectResponse(url="/")


@app.get("/api/me")
async def api_me(request: Request) -> dict[str, Any]:
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401, detail="Nicht authentifiziert")
    return user


@app.post("/api/action")
async def execute_action(request: Request, action: str) -> dict[str, Any]:
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401, detail="Nicht authentifiziert")

    role = user.get("role", "viewer")

    # Role permissions matrix
    permissions = {
        "configure_system": ["developer"],
        "view_debug_logs": ["developer"],
        "edit_workflow": ["developer", "user"],
        "manage_data": ["developer", "user"],
        "view_reports": ["developer", "user", "viewer"],
        "export_data": ["developer", "user", "viewer"],
    }

    allowed_roles = permissions.get(action)
    if not allowed_roles:
        raise HTTPException(status_code=400, detail=f"Unbekannte Aktion: {action}")

    if role not in allowed_roles:
        raise HTTPException(
            status_code=403,
            detail=f"Zugriff verweigert: Rolle '{role}' darf '{action}' nicht ausführen. Benötigt: {allowed_roles}",
        )

    return {
        "status": "success",
        "action": action,
        "executed_by": user.get("username"),
        "role": role,
        "message": f"Aktion '{action}' erfolgreich ausgeführt!",
    }
