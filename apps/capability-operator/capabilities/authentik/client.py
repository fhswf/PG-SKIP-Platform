from __future__ import annotations

import logging
import os
from typing import Any

import requests

logger = logging.getLogger(__name__)


class AuthentikError(Exception):
    """Fehler bei der Kommunikation mit der Authentik-REST-API."""


class AuthentikClient:
    """HTTP-Client fuer die Authentik v3 REST-API im Capability-Operator."""

    def __init__(self, base_url: str, token: str, timeout: float = 15.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    @classmethod
    def from_env(cls) -> "AuthentikClient":
        base_url = os.environ.get("AUTHENTIK_API_URL", "").strip()
        token = os.environ.get("AUTHENTIK_API_TOKEN", "").strip()
        if not base_url or not token:
            raise AuthentikError("AUTHENTIK_API_URL oder AUTHENTIK_API_TOKEN fehlt")
        return cls(base_url=base_url, token=token)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def _request(self, method: str, path: str, **kwargs) -> Any:
        url = f"{self.base_url}/api/v3/{path.lstrip('/')}"
        headers = {**self._headers(), **kwargs.pop("headers", {})}
        try:
            resp = requests.request(
                method, url, headers=headers, timeout=self.timeout, **kwargs
            )
        except requests.RequestException as exc:
            raise AuthentikError(f"Verbindung zu Authentik fehlgeschlagen: {exc}") from exc

        if resp.status_code == 404:
            return None
        if not resp.ok:
            raise AuthentikError(
                f"Authentik API {method} {path} fehlgeschlagen ({resp.status_code}): {resp.text[:500]}"
            )
        if resp.status_code == 204 or not resp.content:
            return None
        return resp.json()

    # --- Suche / Find ---

    def find_first(self, path: str, field: str, value: Any) -> dict[str, Any] | None:
        result = self._request("GET", path, params={field: value})
        if not result:
            return None
        for item in result.get("results", []):
            if item.get(field) == value:
                return item
        return None

    # --- OAuth2 Provider ---

    def get_provider_by_name(self, name: str) -> dict[str, Any] | None:
        return self.find_first("providers/oauth2/", "name", name)

    def create_provider(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "providers/oauth2/", json=payload)

    def update_provider(self, pk: int | str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("PATCH", f"providers/oauth2/{pk}/", json=payload)

    def delete_provider(self, pk: int | str) -> bool:
        self._request("DELETE", f"providers/oauth2/{pk}/")
        return True

    # --- Applications ---

    def get_application(self, slug: str) -> dict[str, Any] | None:
        return self._request("GET", f"core/applications/{slug}/")

    def create_application(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "core/applications/", json=payload)

    def update_application(self, slug: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("PATCH", f"core/applications/{slug}/", json=payload)

    def delete_application(self, slug: str) -> bool:
        self._request("DELETE", f"core/applications/{slug}/")
        return True

    # --- Groups ---

    def get_group_by_name(self, name: str) -> dict[str, Any] | None:
        return self.find_first("core/groups/", "name", name)

    # --- Application Entitlements ---

    def list_entitlements(self, app_slug: str) -> list[dict[str, Any]]:
        # Suche nach Entitlements fuer diese App
        result = self._request("GET", "core/application_entitlements/", params={"search": app_slug})
        if not result:
            return []
        items = []
        for item in result.get("results", []):
            app_obj = item.get("app_obj") or {}
            if app_obj.get("slug") == app_slug or item.get("app") == app_slug:
                items.append(item)
        return items

    def create_entitlement(self, app_pk: str, name: str) -> dict[str, Any]:
        return self._request(
            "POST", "core/application_entitlements/", json={"name": name, "app": app_pk}
        )

    def delete_entitlement(self, pbm_uuid: str) -> bool:
        self._request("DELETE", f"core/application_entitlements/{pbm_uuid}/")
        return True

    # --- Policy Bindings ---

    def list_bindings_for_target(self, target_uuid: str) -> list[dict[str, Any]]:
        result = self._request("GET", "policies/bindings/", params={"target": target_uuid})
        if not result:
            return []
        return [
            item for item in result.get("results", []) if item.get("target") == target_uuid
        ]

    def bind_group_to_target(
        self, target_uuid: str, group_pk: str, order: int = 0
    ) -> dict[str, Any]:
        existing = self.list_bindings_for_target(target_uuid)
        for b in existing:
            if b.get("group") == group_pk:
                return b
        return self._request(
            "POST",
            "policies/bindings/",
            json={"target": target_uuid, "group": group_pk, "order": order},
        )

    # --- Flows & Certificates & Mappings ---

    def get_flow_pk(self, slug: str) -> str | None:
        flow = self.find_first("flows/instances/", "slug", slug)
        return flow.get("pk") if flow else None

    def get_certificate_pk(self, name: str) -> str | None:
        cert = self.find_first("crypto/certificatekeypairs/", "name", name)
        return cert.get("pk") if cert else None

    def get_scope_mapping_pk(self, scope_name: str) -> str | None:
        item = self.find_first("propertymappings/provider/scope/", "scope_name", scope_name)
        return item.get("pk") if item else None

    def get_or_create_roles_scope_mapping(self) -> str:
        pk = self.get_scope_mapping_pk("roles")
        if pk:
            return pk
        payload = {
            "name": "Scope: roles",
            "scope_name": "roles",
            "description": "Maps app roles to ID token",
            "expression": (
                "roles = [e.name for e in request.user.app_entitlements(provider.application)]\n"
                "return {\"roles\": roles}"
            ),
        }
        res = self._request("POST", "propertymappings/provider/scope/", json=payload)
        return res["pk"]
