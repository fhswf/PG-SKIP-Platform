import base64
import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import _decode_jwt_payload, app


def test_decode_jwt_payload() -> None:
    header = base64.urlsafe_b64encode(b'{"alg":"none"}').decode().rstrip("=")
    claims = {
        "sub": "user-123",
        "preferred_username": "stefan",
        "roles": ["developer"],
    }
    payload = (
        base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    )
    token = f"{header}.{payload}."

    decoded = _decode_jwt_payload(token)
    assert decoded["sub"] == "user-123"
    assert decoded["preferred_username"] == "stefan"
    assert decoded["roles"] == ["developer"]


def test_unauthenticated_flow() -> None:
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Authentifizierung erforderlich" in resp.text

    me_resp = client.get("/api/me")
    assert me_resp.status_code == 401


def test_mock_login_and_role_permissions() -> None:
    client = TestClient(app)

    # 1. Login as developer
    login_dev = client.get("/login?mock_role=developer", follow_redirects=True)
    assert login_dev.status_code == 200
    assert "mock.developer" in login_dev.text
    assert "developer" in login_dev.text

    # Developer can perform developer actions
    action_resp = client.post("/api/action?action=configure_system")
    assert action_resp.status_code == 200
    assert action_resp.json()["status"] == "success"

    # Developer can perform user actions
    action_resp = client.post("/api/action?action=edit_workflow")
    assert action_resp.status_code == 200

    # 2. Login as viewer
    client.get("/login?mock_role=viewer", follow_redirects=True)
    me_resp = client.get("/api/me")
    assert me_resp.status_code == 200
    assert me_resp.json()["role"] == "viewer"

    # Viewer CANNOT perform developer actions (403)
    forbidden_resp = client.post("/api/action?action=configure_system")
    assert forbidden_resp.status_code == 403

    # Viewer CANNOT perform user actions (403)
    forbidden_user = client.post("/api/action?action=edit_workflow")
    assert forbidden_user.status_code == 403

    # Viewer CAN perform viewer actions (200)
    allowed_resp = client.post("/api/action?action=view_reports")
    assert allowed_resp.status_code == 200
    assert allowed_resp.json()["status"] == "success"

    # 3. Logout
    logout_resp = client.get("/logout", follow_redirects=True)
    assert logout_resp.status_code == 200
    assert client.get("/api/me").status_code == 401
