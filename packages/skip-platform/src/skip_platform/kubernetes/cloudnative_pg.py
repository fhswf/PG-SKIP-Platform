import asyncio
from typing import Any

from kubernetes.client import ApiException

from ..capabilities.postgresql.database import Database
from .client import MANAGED_BY, custom_objects, read_secret_value

GROUP = "postgresql.cnpg.io"
VERSION = "v1"


class CloudNativePGClient:
    """Datenbanken als CloudNativePG-`DatabaseRole` und -`Database` im Cluster-Namespace.

    CloudNativePG erzeugt das Passwort der Rolle in einem gleichnamigen Secret
    (`username`, `password`); `reclaimPolicy: delete` entfernt Rolle und
    Datenbank, wenn die Ressourcen gelöscht werden.
    """

    def __init__(self, cluster: str, namespace: str, port: int = 5432) -> None:
        self.cluster = cluster
        self.namespace = namespace
        self.host = f"{cluster}-rw.{namespace}.svc.cluster.local"
        self.port = port

    async def ensure_database(
        self,
        *,
        resource_name: str,
        database: str,
        extensions: list[str],
    ) -> Database:
        return await asyncio.to_thread(
            self._ensure, resource_name, database, extensions
        )

    async def delete_database(self, *, resource_name: str) -> None:
        await asyncio.to_thread(self._delete, resource_name)

    def role_manifest(self, resource_name: str, database: str) -> dict[str, Any]:
        return {
            "apiVersion": f"{GROUP}/{VERSION}",
            "kind": "DatabaseRole",
            "metadata": self._metadata(resource_name),
            "spec": {
                "cluster": {"name": self.cluster},
                "name": database,
                "login": True,
                "databaseRoleReclaimPolicy": "delete",
                "password": {
                    "mode": "generate",
                    "secret": resource_name,
                    "criteria": {
                        "length": 48,
                        "digits": 12,
                        "symbols": 0,
                        "allowRepeat": True,
                    },
                },
            },
        }

    def database_manifest(
        self, resource_name: str, database: str, extensions: list[str]
    ) -> dict[str, Any]:
        return {
            "apiVersion": f"{GROUP}/{VERSION}",
            "kind": "Database",
            "metadata": self._metadata(resource_name),
            "spec": {
                "cluster": {"name": self.cluster},
                "name": database,
                "owner": database,
                "databaseReclaimPolicy": "delete",
                # Nur die eigene Rolle darf sich verbinden
                "permissions": {"all": [{"name": "public", "type": "revoke"}]},
                "extensions": [
                    {"name": extension, "ensure": "present"} for extension in extensions
                ],
            },
        }

    @staticmethod
    def is_applied(resource: dict[str, Any]) -> bool:
        return bool((resource.get("status") or {}).get("applied"))

    def _metadata(self, name: str) -> dict[str, Any]:
        return {
            "name": name,
            "namespace": self.namespace,
            "labels": {"app.kubernetes.io/managed-by": MANAGED_BY},
        }

    def _ensure(self, resource_name: str, database: str, extensions: list[str]) -> Database:
        self._apply("databaseroles", self.role_manifest(resource_name, database))
        applied = self._apply(
            "databases", self.database_manifest(resource_name, database, extensions)
        )

        result = Database(name=database, host=self.host, port=self.port, ready=False)

        if not self.is_applied(applied):
            return result

        username = read_secret_value(
            namespace=self.namespace, name=resource_name, key="username"
        )
        password = read_secret_value(
            namespace=self.namespace, name=resource_name, key="password"
        )

        if not username or not password:
            return result

        return result.model_copy(
            update={
                "ready": True,
                "username": username,
                "password": password,
                "ca_cert": read_secret_value(
                    namespace=self.namespace,
                    name=f"{self.cluster}-public-ca",
                    key="ca.crt",
                ),
            }
        )

    def _apply(self, plural: str, body: dict[str, Any]) -> dict[str, Any]:
        api = custom_objects()
        name = body["metadata"]["name"]

        try:
            return api.create_namespaced_custom_object(
                GROUP, VERSION, self.namespace, plural, body
            )
        except ApiException as e:
            if e.status != 409:
                raise

        # Merge-Patch: der Status der vorhandenen Ressource bleibt erhalten
        return api.patch_namespaced_custom_object(
            GROUP, VERSION, self.namespace, plural, name, {"spec": body["spec"]}
        )

    def _delete(self, resource_name: str) -> None:
        api = custom_objects()

        # Erst die Datenbank, dann ihre Besitzerrolle
        for plural in ("databases", "databaseroles"):
            try:
                api.delete_namespaced_custom_object(
                    GROUP, VERSION, self.namespace, plural, resource_name
                )
            except ApiException as e:
                if e.status != 404:
                    raise
