import logging
import os
from functools import lru_cache
from typing import Any

import httpx

logger = logging.getLogger(__name__)

GROUP_ATTRIBUTES = {"managed_by": "skip-platform"}


def app_group_name(namespace: str, app_name: str) -> str:
    """Authentik-Gruppe, die den Zugriff auf eine App-Instanz steuert."""
    return f"app-{namespace}-{app_name}"


def role_group_name(namespace: str, app_name: str, role: str) -> str:
    """Authentik-Gruppe fuer eine spezifische App-Rolle."""
    return f"app-{namespace}-{app_name}:{role}"


class AuthentikClient:
    """Synchroner Client fuer die Authentik v3 REST-API (Gruppen & Mitglieder).

    Alle Methoden sind fehlertolerant: Ist Authentik nicht erreichbar, wird
    geloggt und ein neutrales Ergebnis (None/False/[]) geliefert, damit das
    Deployment selbst nicht scheitert.
    """

    def __init__(self, base_url: str, token: str, timeout: float = 10.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    @classmethod
    def from_env(cls) -> "AuthentikClient":
        return cls(
            os.environ.get("AUTHENTIK_API_URL", "").strip(),
            os.environ.get("AUTHENTIK_API_TOKEN", "").strip(),
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.token)

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=f"{self.base_url}/api/v3",
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/json",
            },
            timeout=self.timeout,
        )

    def _find(self, path: str, field: str, value: str) -> dict[str, Any] | None:
        try:
            with self._client() as client:
                res = client.get(path, params={field: value})
                res.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("Authentik %s?%s=%s: %s", path, field, value, exc)
            return None
        for item in res.json().get("results", []):
            if item.get(field) == value:
                return item
        return None

    def get_group(self, name: str) -> dict[str, Any] | None:
        return self._find("/core/groups/", "name", name)

    def get_user(self, username: str) -> dict[str, Any] | None:
        return self._find("/core/users/", "username", username)

    def create_app_group(self, namespace: str, app_name: str) -> dict[str, Any] | None:
        name = app_group_name(namespace, app_name)
        if existing := self.get_group(name):
            return existing
        payload = {
            "name": name,
            "is_superuser": False,
            "attributes": {
                **GROUP_ATTRIBUTES,
                "skip_app": app_name,
                "skip_namespace": namespace,
            },
        }
        try:
            with self._client() as client:
                res = client.post("/core/groups/", json=payload)
                res.raise_for_status()
        except httpx.HTTPError as exc:
            logger.error("Authentik-Gruppe '%s' konnte nicht erstellt werden: %s", name, exc)
            return None
        logger.info("Authentik-Gruppe '%s' erstellt.", name)
        return res.json()

    def create_role_group(
        self, namespace: str, app_name: str, role: str, parent_pk: str
    ) -> dict[str, Any] | None:
        name = role_group_name(namespace, app_name, role)
        if existing := self.get_group(name):
            return existing
        payload = {
            "name": name,
            "is_superuser": False,
            "parents": [parent_pk],
            "attributes": {
                **GROUP_ATTRIBUTES,
                "skip_app": app_name,
                "skip_namespace": namespace,
                "skip_role": role,
            },
        }
        try:
            with self._client() as client:
                res = client.post("/core/groups/", json=payload)
                res.raise_for_status()
        except httpx.HTTPError as exc:
            logger.error("Authentik-Rollengruppe '%s' konnte nicht erstellt werden: %s", name, exc)
            return None
        logger.info("Authentik-Rollengruppe '%s' erstellt.", name)
        return res.json()

    def create_app_groups(
        self, namespace: str, app_name: str, roles: list[str]
    ) -> dict[str, Any] | None:
        parent = self.create_app_group(namespace, app_name)
        if not parent:
            return None
        for role in roles:
            self.create_role_group(namespace, app_name, role, parent["pk"])
        return parent

    def setup_app_groups(
        self, namespace: str, app_name: str, roles: list[str], owner_username: str
    ) -> bool:
        if not roles:
            roles = ["developer", "user", "viewer"]
        parent = self.create_app_groups(namespace, app_name, roles)
        if not parent:
            return False
        # Besitzer bekommt die hoechste Rolle (erstes Element in roles)
        highest_role = roles[0]
        return self.set_user_role(namespace, app_name, owner_username, highest_role, roles)

    def delete_app_group(
        self, namespace: str, app_name: str, roles: list[str] | None = None
    ) -> bool:
        # Loesche alle Rollengruppen
        if roles:
            for role in roles:
                name = role_group_name(namespace, app_name, role)
                if group := self.get_group(name):
                    try:
                        with self._client() as client:
                            client.delete(f"/core/groups/{group['pk']}/")
                    except httpx.HTTPError as exc:
                        logger.warning("Rollengruppe '%s' konnte nicht geloescht werden: %s", name, exc)
        else:
            # Suche alle Gruppen mit passendem Praefix
            prefix = f"app-{namespace}-{app_name}:"
            try:
                with self._client() as client:
                    res = client.get("/core/groups/", params={"search": prefix})
                    if res.is_success:
                        for item in res.json().get("results", []):
                            if item.get("name", "").startswith(prefix):
                                client.delete(f"/core/groups/{item['pk']}/")
            except httpx.HTTPError as exc:
                logger.warning("Suche nach Rollengruppen fuer %s/%s fehlgeschlagen: %s", namespace, app_name, exc)

        # Loesche die Hauptgruppe
        name = app_group_name(namespace, app_name)
        group = self.get_group(name)
        if not group:
            return True
        try:
            with self._client() as client:
                res = client.delete(f"/core/groups/{group['pk']}/")
                res.raise_for_status()
        except httpx.HTTPError as exc:
            logger.error("Authentik-Gruppe '%s' konnte nicht geloescht werden: %s", name, exc)
            return False
        logger.info("Authentik-Gruppe '%s' geloescht.", name)
        return True

    def _set_group_users(self, group: dict[str, Any], users: list[Any]) -> bool:
        try:
            with self._client() as client:
                res = client.patch(f"/core/groups/{group['pk']}/", json={"users": users})
                res.raise_for_status()
        except httpx.HTTPError as exc:
            logger.error(
                "Mitglieder der Authentik-Gruppe '%s' konnten nicht gesetzt werden: %s",
                group.get("name"),
                exc,
            )
            return False
        return True

    def set_user_role(
        self,
        namespace: str,
        app_name: str,
        username: str,
        target_role: str,
        available_roles: list[str],
    ) -> bool:
        parent = self.create_app_groups(namespace, app_name, available_roles)
        if not parent:
            return False
        user = self.get_user(username)
        if not user:
            logger.warning("Benutzer '%s' in Authentik nicht gefunden.", username)
            return False

        # Aus allen anderen Rollengruppen dieser App entfernen
        for r in available_roles:
            if r == target_role:
                continue
            r_group = self.get_group(role_group_name(namespace, app_name, r))
            if r_group and user["pk"] in r_group.get("users", []):
                new_users = [pk for pk in r_group.get("users", []) if pk != user["pk"]]
                self._set_group_users(r_group, new_users)

        # Zur Ziel-Rollengruppe hinzufuegen
        target_group = self.get_group(role_group_name(namespace, app_name, target_role))
        if not target_group:
            target_group = self.create_role_group(namespace, app_name, target_role, parent["pk"])
            if not target_group:
                return False
        current_users = list(target_group.get("users", []))
        if user["pk"] not in current_users:
            if not self._set_group_users(target_group, current_users + [user["pk"]]):
                return False

        # Auch sicherstellen, dass der Benutzer in der Elterngruppe vorhanden ist
        parent_users = list(parent.get("users", []))
        if user["pk"] not in parent_users:
            self._set_group_users(parent, parent_users + [user["pk"]])

        return True

    def remove_user_from_app(
        self,
        namespace: str,
        app_name: str,
        username: str,
        available_roles: list[str] | None = None,
    ) -> bool:
        user = self.get_user(username)
        if not user:
            return False

        roles_to_check = available_roles or ["developer", "user", "viewer"]
        for r in roles_to_check:
            r_group = self.get_group(role_group_name(namespace, app_name, r))
            if r_group and user["pk"] in r_group.get("users", []):
                self._set_group_users(
                    r_group, [pk for pk in r_group.get("users", []) if pk != user["pk"]]
                )

        parent = self.get_group(app_group_name(namespace, app_name))
        if parent and user["pk"] in parent.get("users", []):
            self._set_group_users(
                parent, [pk for pk in parent.get("users", []) if pk != user["pk"]]
            )
        return True

    def add_user_to_app_group(self, namespace: str, app_name: str, username: str) -> bool:
        return self.set_user_role(namespace, app_name, username, "viewer", ["developer", "user", "viewer"])

    def remove_user_from_app_group(
        self, namespace: str, app_name: str, username: str
    ) -> bool:
        return self.remove_user_from_app(namespace, app_name, username)

    def get_app_members_with_roles(
        self, namespace: str, app_name: str, roles: list[str]
    ) -> list[dict[str, Any]]:
        members_map: dict[str, dict[str, Any]] = {}
        for role in roles:
            r_group = self.get_group(role_group_name(namespace, app_name, role))
            if not r_group:
                continue
            for member in r_group.get("users_obj", []):
                u = member.get("username")
                if u and u not in members_map:
                    members_map[u] = {
                        "username": u,
                        "name": member.get("name"),
                        "email": member.get("email"),
                        "role": role,
                    }

        # Falls Mitglieder nur in der Eltern-Gruppe sind (ohne explizite Rolle):
        parent = self.get_group(app_group_name(namespace, app_name))
        if parent:
            default_r = roles[-1] if roles else "viewer"
            for member in parent.get("users_obj", []):
                u = member.get("username")
                if u and u not in members_map:
                    members_map[u] = {
                        "username": u,
                        "name": member.get("name"),
                        "email": member.get("email"),
                        "role": default_r,
                    }

        return list(members_map.values())

    def get_app_group_members(self, namespace: str, app_name: str) -> list[dict[str, Any]]:
        return self.get_app_members_with_roles(namespace, app_name, ["developer", "user", "viewer"])

    def is_member(self, namespace: str, app_name: str, username: str) -> bool:
        parent = self.get_group(app_group_name(namespace, app_name))
        if parent and any(m.get("username") == username for m in parent.get("users_obj", [])):
            return True
        # Pruefe auch Rollengruppen
        return any(
            m.get("username") == username
            for m in self.get_app_group_members(namespace, app_name)
        )

    def search_users(self, query: str = "") -> list[dict[str, Any]]:
        params = {"search": query} if query else {}
        try:
            with self._client() as client:
                res = client.get("/core/users/", params=params)
                res.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("Benutzersuche in Authentik fehlgeschlagen: %s", exc)
            return []
        return [
            {
                "username": user.get("username"),
                "name": user.get("name"),
                "email": user.get("email"),
            }
            for user in res.json().get("results", [])
            if user.get("is_active") and user.get("type") == "internal"
        ]


@lru_cache
def get_authentik_client() -> AuthentikClient | None:
    """Konfigurierter Client oder None, wenn AUTHENTIK_API_URL/-TOKEN fehlen."""
    client = AuthentikClient.from_env()
    if not client.is_configured:
        logger.warning(
            "Authentik nicht konfiguriert - App-Gruppen und Sharing sind deaktiviert."
        )
        return None
    return client
