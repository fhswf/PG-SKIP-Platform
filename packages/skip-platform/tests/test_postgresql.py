import asyncio

import pytest
from kubernetes.client import ApiException

from skip_platform.capabilities.models import CapabilityClaimSpec, ClaimContext
from skip_platform.capabilities.postgresql import provider as module
from skip_platform.capabilities.postgresql.database import Database
from skip_platform.capabilities.postgresql.provider import PostgreSQLProvider
from skip_platform.kubernetes import cloudnative_pg
from skip_platform.kubernetes.cloudnative_pg import CloudNativePGClient

CONTEXT = ClaimContext(name="db", namespace="team", uid="1234-abcd", generation=1)
SPEC = CapabilityClaimSpec(capability="postgresql", parameters={"extensions": ["vector"]})


class FakeDatabaseClient:
    def __init__(self, ready: bool):
        self.ready = ready
        self.calls: list[tuple] = []

    async def ensure_database(self, *, resource_name, database, extensions):
        self.calls.append(("ensure", resource_name, database, extensions))
        return Database(
            name=database,
            host="pg.db.svc",
            port=5432,
            ready=self.ready,
            username=database if self.ready else None,
            password="p@ss" if self.ready else None,
            ca_cert="CA" if self.ready else None,
        )

    async def delete_database(self, *, resource_name):
        self.calls.append(("delete", resource_name))


@pytest.fixture
def secrets(monkeypatch):
    store: dict[str, dict] = {}
    monkeypatch.setattr(
        module, "ensure_secret",
        lambda *, namespace, name, data, labels: store.__setitem__(name, dict(data)),
    )
    monkeypatch.setattr(
        module, "delete_secret", lambda *, namespace, name: store.pop(name, None)
    )
    return store


def test_ready_database(secrets):
    client = FakeDatabaseClient(ready=True)
    provider = PostgreSQLProvider(database_client=client)

    result = asyncio.run(provider.reconcile(CONTEXT, SPEC))

    assert result.ready
    assert result.outputs == {
        "host": "pg.db.svc",
        "port": 5432,
        "database": "c_1234abcd",
        "secretName": "db-postgresql",
    }
    assert client.calls == [("ensure", "claim-1234-abcd", "c_1234abcd", ["vector"])]

    secret = secrets["db-postgresql"]
    assert secret["uri"] == "postgresql://c_1234abcd:p%40ss@pg.db.svc:5432/c_1234abcd?sslmode=require"
    assert secret["ca.crt"] == "CA"

    asyncio.run(provider.delete(CONTEXT))
    assert client.calls[-1] == ("delete", "claim-1234-abcd")
    assert secrets == {}


def test_pending_database(secrets):
    result = asyncio.run(
        PostgreSQLProvider(database_client=FakeDatabaseClient(ready=False)).reconcile(CONTEXT, SPEC)
    )

    assert not result.ready
    assert result.reason == "DatabasePending"
    assert secrets == {}


class FakeCustomObjects:
    def __init__(self, applied: bool):
        self.applied = applied
        self.objects: dict[tuple, dict] = {}

    def create_namespaced_custom_object(self, group, version, namespace, plural, body):
        key = (plural, body["metadata"]["name"])
        if key in self.objects:
            raise ApiException(status=409)
        self.objects[key] = body
        return {**body, "status": {"applied": self.applied}}

    def patch_namespaced_custom_object(self, group, version, namespace, plural, name, body):
        self.objects[(plural, name)]["spec"] = body["spec"]
        return {**self.objects[(plural, name)], "status": {"applied": self.applied}}

    def delete_namespaced_custom_object(self, group, version, namespace, plural, name):
        if (plural, name) not in self.objects:
            raise ApiException(status=404)
        del self.objects[(plural, name)]


@pytest.mark.parametrize(("applied", "ready"), [(False, False), (True, True)])
def test_cloudnative_pg_client(monkeypatch, applied, ready):
    api = FakeCustomObjects(applied)
    secrets = {
        ("db", "claim-x"): {"username": "c_x", "password": "pw"},
        ("db", "platform-postgres-public-ca"): {"ca.crt": "CA"},
    }
    monkeypatch.setattr(cloudnative_pg, "custom_objects", lambda: api)
    monkeypatch.setattr(
        cloudnative_pg, "read_secret_value",
        lambda *, namespace, name, key: secrets.get((namespace, name), {}).get(key),
    )
    client = CloudNativePGClient(cluster="platform-postgres", namespace="db")

    for _ in range(2):  # zweiter Lauf patcht die vorhandenen Ressourcen
        database = asyncio.run(
            client.ensure_database(resource_name="claim-x", database="c_x", extensions=["vector"])
        )

    assert database.ready is ready
    assert database.host == "platform-postgres-rw.db.svc.cluster.local"
    if ready:
        assert (database.username, database.password, database.ca_cert) == ("c_x", "pw", "CA")

    role = api.objects[("databaseroles", "claim-x")]["spec"]
    db = api.objects[("databases", "claim-x")]["spec"]
    assert role["name"] == "c_x" and role["password"]["secret"] == "claim-x"
    assert db["owner"] == "c_x"
    assert db["extensions"] == [{"name": "vector", "ensure": "present"}]
    assert db["databaseReclaimPolicy"] == "delete"

    asyncio.run(client.delete_database(resource_name="claim-x"))
    asyncio.run(client.delete_database(resource_name="claim-x"))
    assert api.objects == {}
