import logging
import os
from typing import Any

import httpx

logger = logging.getLogger(__name__)

AUTHENTIK_API_URL = os.environ.get("AUTHENTIK_API_URL", "http://authentik-server:9000").rstrip("/")
AUTHENTIK_API_TOKEN = os.environ.get("AUTHENTIK_API_TOKEN", "").strip()


def app_group_name(namespace: str, app_name: str) -> str:
    """Generiert den eindeutigen Gruppennamen für eine App-Instanz."""
    return f"app-{namespace}-{app_name}"


class AuthentikClient:
    """Client für die Authentik v3 REST API zur Verwaltung von Gruppen und Mitgliedschaften."""

    def __init__(self, base_url: str = AUTHENTIK_API_URL, token: str = AUTHENTIK_API_TOKEN):
        self.base_url = base_url
        self.token = token
        self.headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.token)

    async def get_group(self, name: str) -> dict[str, Any] | None:
        """Sucht eine Gruppe anhand ihres Namens."""
        if not self.is_configured:
            return None
        url = f"{self.base_url}/api/v3/core/groups/?name={name}"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.get(url, headers=self.headers)
                if res.status_code == 200:
                    data = res.json()
                    results = data.get("results", [])
                    for group in results:
                        if group.get("name") == name:
                            return group
                return None
        except Exception as exc:
            logger.warning("Fehler beim Abrufen der Authentik-Gruppe '%s': %s", name, exc)
            return None

    async def get_user(self, username: str) -> dict[str, Any] | None:
        """Sucht einen Benutzer anhand seines Benutzernamens."""
        if not self.is_configured:
            return None
        url = f"{self.base_url}/api/v3/core/users/?username={username}"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.get(url, headers=self.headers)
                if res.status_code == 200:
                    data = res.json()
                    results = data.get("results", [])
                    for user in results:
                        if user.get("username") == username:
                            return user
                return None
        except Exception as exc:
            logger.warning("Fehler beim Abrufen des Authentik-Benutzers '%s': %s", username, exc)
            return None

    async def create_app_group(self, namespace: str, app_name: str) -> dict[str, Any] | None:
        """Erstellt eine neue Gruppe für eine App-Instanz in Authentik."""
        if not self.is_configured:
            return None
        group_name = app_group_name(namespace, app_name)
        existing = await self.get_group(group_name)
        if existing:
            return existing

        url = f"{self.base_url}/api/v3/core/groups/"
        payload = {
            "name": group_name,
            "is_superuser": false if False else False,
            "attributes": {
                "skip_app": app_name,
                "skip_namespace": namespace,
                "managed_by": "skip-platform",
            },
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(url, json=payload, headers=self.headers)
                if res.status_code in (200, 201):
                    logger.info("Authentik-Gruppe '%s' erfolgreich erstellt.", group_name)
                    return res.json()
                logger.error(
                    "Fehler beim Erstellen der Authentik-Gruppe '%s': %d - %s",
                    group_name,
                    res.status_code,
                    res.text,
                )
                return None
        except Exception as exc:
            logger.warning("Konnte Authentik-Gruppe '%s' nicht erstellen: %s", group_name, exc)
            return None

    async def delete_app_group(self, namespace: str, app_name: str) -> bool:
        """Löscht die dynamische Gruppe einer App in Authentik."""
        if not self.is_configured:
            return False
        group_name = app_group_name(namespace, app_name)
        group = await self.get_group(group_name)
        if not group:
            return True

        pk = group.get("pk")
        url = f"{self.base_url}/api/v3/core/groups/{pk}/"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.delete(url, headers=self.headers)
                if res.status_code in (200, 204):
                    logger.info("Authentik-Gruppe '%s' (pk=%s) gelöscht.", group_name, pk)
                    return True
                logger.error(
                    "Fehler beim Löschen der Authentik-Gruppe '%s': %d - %s",
                    group_name,
                    res.status_code,
                    res.text,
                )
                return False
        except Exception as exc:
            logger.warning("Konnte Authentik-Gruppe '%s' nicht löschen: %s", group_name, exc)
            return False

    async def add_user_to_app_group(self, namespace: str, app_name: str, username: str) -> bool:
        """Fügt einen Benutzer zur App-Gruppe in Authentik hinzu."""
        if not self.is_configured:
            return False
        group = await self.create_app_group(namespace, app_name)
        if not group:
            return False

        user = await self.get_user(username)
        if not user:
            logger.warning("Benutzer '%s' in Authentik nicht gefunden.", username)
            return False

        group_pk = group["pk"]
        user_pk = user["pk"]

        # Aktuelle Mitgliederliste abrufen und erweitern
        current_users = group.get("users", [])
        if user_pk in current_users:
            return True

        url = f"{self.base_url}/api/v3/core/groups/{group_pk}/"
        new_users = list(set(current_users + [user_pk]))
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.patch(url, json={"users": new_users}, headers=self.headers)
                if res.status_code in (200, 201):
                    logger.info(
                        "Benutzer '%s' (pk=%s) zu Authentik-Gruppe '%s' hinzugefügt.",
                        username,
                        user_pk,
                        group.get("name"),
                    )
                    return True
                logger.error(
                    "Fehler beim Hinzufügen von Benutzer '%s' zu Gruppe '%s': %d - %s",
                    username,
                    group.get("name"),
                    res.status_code,
                    res.text,
                )
                return False
        except Exception as exc:
            logger.warning("Fehler beim Hinzufügen des Benutzers zur Gruppe: %s", exc)
            return False

    async def remove_user_from_app_group(self, namespace: str, app_name: str, username: str) -> bool:
        """Entfernt einen Benutzer aus der App-Gruppe in Authentik."""
        if not self.is_configured:
            return False
        group_name = app_group_name(namespace, app_name)
        group = await self.get_group(group_name)
        if not group:
            return False

        user = await self.get_user(username)
        if not user:
            return False

        group_pk = group["pk"]
        user_pk = user["pk"]
        current_users = group.get("users", [])

        if user_pk not in current_users:
            return True

        new_users = [u for u in current_users if u != user_pk]
        url = f"{self.base_url}/api/v3/core/groups/{group_pk}/"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.patch(url, json={"users": new_users}, headers=self.headers)
                if res.status_code in (200, 201):
                    logger.info(
                        "Benutzer '%s' aus Authentik-Gruppe '%s' entfernt.",
                        username,
                        group_name,
                    )
                    return True
                return False
        except Exception as exc:
            logger.warning("Fehler beim Entfernen des Benutzers aus der Gruppe: %s", exc)
            return False

    async def get_app_group_members(self, namespace: str, app_name: str) -> list[dict[str, Any]]:
        """Gibt die Liste aller Mitglieder (Objekte) einer App-Gruppe zurück."""
        if not self.is_configured:
            return []
        group_name = app_group_name(namespace, app_name)
        group = await self.get_group(group_name)
        if not group:
            return []

        users_obj = group.get("users_obj", [])
        return [
            {
                "pk": u.get("pk"),
                "username": u.get("username"),
                "name": u.get("name"),
                "email": u.get("email"),
            }
            for u in users_obj
        ]

    async def search_users(self, query: str = "") -> list[dict[str, Any]]:
        """Sucht nach Benutzern in Authentik zur Autovervollständigung in der UI."""
        if not self.is_configured:
            return []
        url = f"{self.base_url}/api/v3/core/users/?search={query}" if query else f"{self.base_url}/api/v3/core/users/"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.get(url, headers=self.headers)
                if res.status_code == 200:
                    data = res.json()
                    results = data.get("results", [])
                    return [
                        {
                            "username": u.get("username"),
                            "name": u.get("name"),
                            "email": u.get("email"),
                        }
                        for u in results
                        if u.get("is_active") and u.get("type") == "internal"
                    ]
                return []
        except Exception as exc:
            logger.warning("Fehler bei Benutzersuche in Authentik: %s", exc)
            return []


# Singleton-Instanz
authentik = AuthentikClient()
