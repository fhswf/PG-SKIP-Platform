import base64
from functools import cache
from typing import Mapping, cast

from kubernetes import client, config
from kubernetes.client import ApiException

MANAGED_BY = "skip-platform"


@cache
def _load_config() -> None:
    """Erst In-Cluster, dann Kubeconfig als Fallback."""
    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()


@cache
def core_v1() -> client.CoreV1Api:
    _load_config()
    return client.CoreV1Api()


@cache
def networking_v1() -> client.NetworkingV1Api:
    _load_config()
    return client.NetworkingV1Api()


@cache
def custom_objects() -> client.CustomObjectsApi:
    _load_config()
    return client.CustomObjectsApi()


def ensure_secret(
    *,
    namespace: str,
    name: str,
    data: Mapping[str, str],
    labels: Mapping[str, str] | None = None,
) -> None:
    """Erstellt das Secret oder aktualisiert es mit `data`."""
    secret = client.V1Secret(
        metadata=client.V1ObjectMeta(
            name=name,
            namespace=namespace,
            labels={"app.kubernetes.io/managed-by": MANAGED_BY, **(labels or {})},
        ),
        type="Opaque",
        string_data=dict(data),
    )

    try:
        core_v1().patch_namespaced_secret(name=name, namespace=namespace, body=secret)
    except ApiException as e:
        if e.status != 404:
            raise

        core_v1().create_namespaced_secret(namespace=namespace, body=secret)


def delete_secret(*, namespace: str, name: str) -> None:
    """Löscht das Secret; ein fehlendes Secret ist kein Fehler."""
    try:
        core_v1().delete_namespaced_secret(name=name, namespace=namespace)
    except ApiException as e:
        if e.status != 404:
            raise


def read_secret_value(*, namespace: str, name: str, key: str) -> str | None:
    """Liefert den dekodierten Wert unter `key` oder None, falls nicht vorhanden."""
    try:
        secret = cast(
            client.V1Secret,
            core_v1().read_namespaced_secret(name=name, namespace=namespace),
        )
    except ApiException as e:
        if e.status == 404:
            return None
        raise

    encoded = (secret.data or {}).get(key)

    if encoded is None:
        return None

    return base64.b64decode(encoded).decode("utf-8")
