import kopf

import litellm_client
from k8s import create_secret


GROUP = "platform.skip.io"
VERSION = "v1alpha1"
RESOURCE_PLURAL = "litellmkeys"


@kopf.on.create(GROUP, VERSION, RESOURCE_PLURAL)
def create_key(spec, name, namespace, **_):
    alias = f"{namespace}-{spec['team']}"

    existing = litellm_client.get_key_by_alias(alias)
    if existing is None:
        key = litellm_client.generate_key(
            alias=alias,
            max_budget=spec.get("budget", 50),
            models=spec.get("models", []),
        )
    else:
        key = existing

    create_secret(namespace, f"llm-key-{spec['team']}", key)
    return {"keyAlias": alias, "phase": "Ready"}


@kopf.on.update(GROUP, VERSION, RESOURCE_PLURAL)
def update_key(spec, old, new, namespace, **_):
    alias = f"{namespace}-{spec['team']}"
    litellm_client.update_key(
        alias=alias,
        max_budget=spec.get("budget"),
        models=spec.get("models"),
    )
    return {"phase": "Ready", "lastUpdated": "..."}


@kopf.on.delete(GROUP, VERSION, RESOURCE_PLURAL)
def delete_key(spec, namespace, **_):
    alias = f"{namespace}-{spec['team']}"
    litellm_client.delete_key(alias)


@kopf.timer(GROUP, VERSION, RESOURCE_PLURAL, interval=300)
def check_drift(spec, namespace, **_):
    alias = f"{namespace}-{spec['team']}"
    actual = litellm_client.get_key_by_alias(alias)
    if actual is None:
        raise kopf.TemporaryError("Key fehlt in LiteLLM, wird neu erzeugt", delay=10)
