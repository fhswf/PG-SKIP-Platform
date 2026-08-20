import os
import re
import secrets
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from kubernetes import client, config
from pydantic import BaseModel, Field

from auth import AuthenticatedUser, get_current_user

CATALOG = dict(group="platform.skip.de", version="v1alpha1", plural="apptemplates")
INSTANCE_GROUP = "kro.run"
OWNER_LABEL = "platform.skip.de/owner"
TEMPLATE_LABEL = "platform.skip.de/template"

ALLOWED_NAMESPACES = {
    namespace.strip()
    for namespace in os.environ.get("ALLOWED_NAMESPACES", "team-data").split(",")
    if namespace.strip()
}

NAME_RE = re.compile(r"^[a-z0-9]([-a-z0-9]{0,44}[a-z0-9])?$")


def _load_kubernetes_config() -> None:
    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()


@asynccontextmanager
async def lifespan(_: FastAPI):
    _load_kubernetes_config()
    yield


app = FastAPI(
    title="SKIP platform backend",
    version="0.2.0",
    description="Deploy KRO-managed application templates to Kubernetes.",
    lifespan=lifespan,
)


def custom_objects() -> client.CustomObjectsApi:
    return client.CustomObjectsApi()


def extensions() -> client.ApiextensionsV1Api:
    return client.ApiextensionsV1Api()


def core_api() -> client.CoreV1Api:
    return client.CoreV1Api()


def current_user(user: AuthenticatedUser = Depends(get_current_user)) -> str:
    """Extrahiert den Benutzernamen aus dem verifizierten JWT-Token oder Dev-Fallback."""
    return user.username


@app.get("/api/me", tags=["Auth"])
def me(user: AuthenticatedUser = Depends(get_current_user)):
    """Gibt das Profil und die Gruppen des aktuell eingeloggten Benutzers zurück."""
    return {
        "username": user.username,
        "email": user.email,
        "groups": user.groups,
    }


def owner_label_value(user: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", user)[:63]


def get_template(name: str) -> dict:
    try:
        return custom_objects().get_cluster_custom_object(**CATALOG, name=name)
    except client.ApiException as exc:
        if exc.status == 404:
            raise HTTPException(404, f"Template '{name}' nicht im Katalog") from exc
        raise


def resolve_crd(kind: str):
    for crd in extensions().list_custom_resource_definition().items:
        if crd.spec.group == INSTANCE_GROUP and crd.spec.names.kind == kind:
            return crd
    raise HTTPException(
        500, f"Keine CRD fuer Kind '{kind}' -- RGD nicht angewendet oder nicht Active?"
    )


def crd_served_version(crd) -> str:
    return next(version.name for version in crd.spec.versions if version.served)


def instance_api(template_name: str):
    template = get_template(template_name)
    kind = template["spec"]["templateRef"]["kind"]
    crd = resolve_crd(kind)
    return template, crd, crd_served_version(crd), crd.spec.names.plural


@app.get("/healthz", tags=["Status"])
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/templates", tags=["Templates"])
def list_templates(_: str = Depends(current_user)):
    items = custom_objects().list_cluster_custom_object(**CATALOG)["items"]
    return [
        {
            "name": item["metadata"]["name"],
            "displayName": item["spec"]["displayName"],
            "summary": item["spec"].get("summary", ""),
            "category": item["spec"].get("category", ""),
            "tags": item["spec"].get("tags", []),
            "maturity": item["spec"].get("maturity", "experimental"),
            "version": item["spec"]["version"],
            "icon": item["spec"].get("icon", {}),
        }
        for item in items
    ]


@app.get("/api/templates/{name}/schema", tags=["Templates"])
def form_schema(name: str, _: str = Depends(current_user)):
    template, crd, version, _ = instance_api(name)
    version_schema = next(item for item in crd.spec.versions if item.name == version)
    spec_schema = version_schema.schema.open_apiv3_schema.to_dict()["properties"][
        "spec"
    ]

    hints = template["spec"].get("formHints", {})
    hidden = set(hints.get("hidden", []))
    spec_schema["properties"] = {
        key: value
        for key, value in spec_schema.get("properties", {}).items()
        if key not in hidden
    }
    spec_schema["required"] = [
        key for key in (spec_schema.get("required") or []) if key not in hidden
    ]
    return {"schema": spec_schema, "formHints": hints}


class DeployRequest(BaseModel):
    template: str
    name: str
    namespace: str
    values: dict = Field(default_factory=dict)


@app.post("/api/apps", status_code=201, tags=["Applications"])
def deploy(request: DeployRequest, user: str = Depends(current_user)):
    if request.namespace not in ALLOWED_NAMESPACES:
        raise HTTPException(403, f"Namespace '{request.namespace}' nicht erlaubt")
    if not NAME_RE.fullmatch(request.name):
        raise HTTPException(
            422, "Name: Kleinbuchstaben/Ziffern/Bindestriche, max. 46 Zeichen"
        )

    template, _, version, plural = instance_api(request.template)
    kind = template["spec"]["templateRef"]["kind"]
    provisioning = template["spec"].get("provisioning", {})

    spec = dict(request.values)
    token_plan = []
    for token_secret in provisioning.get("tokenSecrets", []):
        secret_name = f"{request.name}-{token_secret['specField'].lower()[:20]}"
        key = token_secret.get("key", "token")
        spec[token_secret["specField"]] = {"name": secret_name, "key": key}
        token_plan.append((secret_name, key, int(token_secret.get("lengthBytes", 24))))

    instance = {
        "apiVersion": f"{INSTANCE_GROUP}/{version}",
        "kind": kind,
        "metadata": {
            "name": request.name,
            "namespace": request.namespace,
            "labels": {
                OWNER_LABEL: owner_label_value(user),
                TEMPLATE_LABEL: request.template,
            },
        },
        "spec": spec,
    }
    objects = custom_objects()
    try:
        objects.create_namespaced_custom_object(
            INSTANCE_GROUP,
            version,
            request.namespace,
            plural,
            instance,
            dry_run="All",
        )
    except client.ApiException as exc:
        raise HTTPException(
            422, f"Validierung fehlgeschlagen: {exc.reason} -- {exc.body}"
        ) from exc

    try:
        created = objects.create_namespaced_custom_object(
            INSTANCE_GROUP, version, request.namespace, plural, instance
        )
    except client.ApiException as exc:
        if exc.status == 409:
            raise HTTPException(409, f"'{request.name}' existiert bereits") from exc
        raise

    owner_reference = client.V1OwnerReference(
        api_version=created["apiVersion"],
        kind=created["kind"],
        name=created["metadata"]["name"],
        uid=created["metadata"]["uid"],
    )
    for secret_name, key, length in token_plan:
        core_api().create_namespaced_secret(
            request.namespace,
            client.V1Secret(
                metadata=client.V1ObjectMeta(
                    name=secret_name,
                    owner_references=[owner_reference],
                    labels={TEMPLATE_LABEL: request.template},
                ),
                string_data={key: secrets.token_hex(length)},
            ),
        )

    return {
        "template": request.template,
        "namespace": request.namespace,
        "name": request.name,
    }


def summarize(template: str, instance: dict) -> dict:
    status = instance.get("status", {}) or {}
    conditions = status.get("conditions", []) or []
    failing = [
        condition
        for condition in conditions
        if condition.get("status") not in (None, "True")
    ]
    if status.get("availableReplicas"):
        phase = "Running"
    elif failing:
        phase = "Failed"
    else:
        phase = "Deploying"
    return {
        "template": template,
        "name": instance["metadata"]["name"],
        "namespace": instance["metadata"]["namespace"],
        "phase": phase,
        "message": failing[0].get("message") if failing else None,
        "status": status,
    }


@app.get("/api/apps", tags=["Applications"])
def my_apps(user: str = Depends(current_user)):
    selector = f"{OWNER_LABEL}={owner_label_value(user)}"
    result = []
    objects = custom_objects()
    for template in objects.list_cluster_custom_object(**CATALOG)["items"]:
        template_name = template["metadata"]["name"]
        try:
            _, _, version, plural = instance_api(template_name)
        except HTTPException:
            continue
        instances = objects.list_cluster_custom_object(
            INSTANCE_GROUP, version, plural, label_selector=selector
        )["items"]
        result.extend(summarize(template_name, item) for item in instances)
    return result


def authorize(instance: dict, user: str) -> None:
    owner = instance["metadata"].get("labels", {}).get(OWNER_LABEL)
    if owner != owner_label_value(user):
        raise HTTPException(403, "Nicht deine App")


@app.get("/api/apps/{template}/{namespace}/{name}", tags=["Applications"])
def app_status(
    template: str, namespace: str, name: str, user: str = Depends(current_user)
):
    _, _, version, plural = instance_api(template)
    try:
        instance = custom_objects().get_namespaced_custom_object(
            INSTANCE_GROUP, version, namespace, plural, name
        )
    except client.ApiException as exc:
        if exc.status == 404:
            raise HTTPException(404, "App nicht gefunden") from exc
        raise
    authorize(instance, user)
    return summarize(template, instance)


@app.delete(
    "/api/apps/{template}/{namespace}/{name}",
    status_code=204,
    tags=["Applications"],
)
def delete_app(
    template: str, namespace: str, name: str, user: str = Depends(current_user)
) -> Response:
    _, _, version, plural = instance_api(template)
    try:
        instance = custom_objects().get_namespaced_custom_object(
            INSTANCE_GROUP, version, namespace, plural, name
        )
    except client.ApiException as exc:
        if exc.status == 404:
            raise HTTPException(404, "App nicht gefunden") from exc
        raise
    authorize(instance, user)
    custom_objects().delete_namespaced_custom_object(
        INSTANCE_GROUP, version, namespace, plural, name
    )
    return Response(status_code=204)
