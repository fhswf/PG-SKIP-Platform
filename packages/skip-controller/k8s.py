import kopf
import kubernetes.client
from kubernetes.client.rest import ApiException

def create_secret(namespace: str, name: str, key_data: dict) -> None:
    secret = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {
            "name": name,
            "namespace": namespace,
            "labels": {
                "app.kubernetes.io/managed-by": "litellm-operator",
            },
        },
        "type": "Opaque",
        "stringData": {
            "LITELLM_API_KEY": key_data["key"],       # der sk-... Klartext
            "LITELLM_KEY_ALIAS": key_data["alias"],
        },
    }

    # Setzt die ownerReference auf die LiteLLMKey-Resource,
    # die den aktuellen Handler ausgelöst hat
    kopf.adopt(secret)

    api = kubernetes.client.CoreV1Api()
    try:
        api.create_namespaced_secret(namespace=namespace, body=secret)
    except ApiException as e:
        if e.status == 409:
            # Secret existiert schon (z.B. Retry nach Teilerfolg) → aktualisieren
            api.patch_namespaced_secret(name=name, namespace=namespace, body=secret)
        else:
            raise
