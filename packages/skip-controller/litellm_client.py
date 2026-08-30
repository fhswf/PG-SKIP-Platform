import os
import requests

BASE_URL = os.environ["LITELLM_URL"]
MASTER_KEY = os.environ["LITELLM_MASTER_KEY"]

_session = requests.Session()
_session.headers.update({"Authorization": f"Bearer {MASTER_KEY}"})


def _url(path: str) -> str:
    if not path.startswith("/"):
        raise ValueError("LiteLLM API paths must start with '/'")
    return f"{BASE_URL.rstrip('/')}{path}"


class KeyNotFoundError(Exception):
    def __init__(self, alias: str):
        super().__init__(f"Kein LiteLLM-Key mit Alias '{alias}' gefunden")


def generate_key(alias: str, max_budget: float, models: list[str]) -> dict:
    resp = _session.post(_url("/key/generate"), json={
        "key_alias": alias,
        "max_budget": max_budget,          # USD
        "budget_duration": "30d",          # Budget resettet monatlich
        "models": models,                  # leere Liste = alle Modelle
        "metadata": {"managed-by": "litellm-operator"},
    })
    resp.raise_for_status()
    data = resp.json()
    return {"key": data["key"], "alias": alias}


def get_key_by_alias(alias: str) -> dict | None:
    resp = _session.get(_url("/key/list"), params={
        "key_alias": alias,
        "return_full_object": True,
    })
    resp.raise_for_status()
    keys = resp.json().get("keys", [])
    if not keys:
        return None
    k = keys[0]
    return {
        "alias": alias,
        "token_hash": k["token"],      # gehashter Key, NICHT der sk-... Wert
        "max_budget": k.get("max_budget"),
        "spend": k.get("spend", 0),
    }


def update_key(alias: str, max_budget: float | None = None,
               models: list[str] | None = None) -> None:
    existing = get_key_by_alias(alias)
    if existing is None:
        raise KeyNotFoundError(alias)

    payload = {"key": existing["token_hash"]}   # Update geht über den Hash
    if max_budget is not None:
        payload["max_budget"] = max_budget
    if models is not None:
        payload["models"] = models

    resp = _session.post(_url("/key/update"), json=payload)
    resp.raise_for_status()


def delete_key(alias: str) -> None:
    existing = get_key_by_alias(alias)
    if existing is None:
        return  # schon weg — Delete ist idempotent, kein Fehler
    resp = _session.post(_url("/key/delete"), json={
        "keys": [existing["token_hash"]],
    })
    resp.raise_for_status()
