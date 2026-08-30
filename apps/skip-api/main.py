import os
import re
import secrets
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response
from kubernetes import client, config
from pydantic import BaseModel, Field

from auth import AuthenticatedUser, get_current_user
from authentik_client import authentik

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
    version="0.3.1",
    description="Deploy KRO-managed application templates to Kubernetes with Authentik RBAC and user namespaces.",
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


def user_namespace_name(username: str) -> str:
    """Erzeugt einen konformen Kubernetes-Namespace-Namen für einen Benutzer."""
    cleaned = re.sub(r"[^a-z0-9-]", "-", f"user-{username.lower()}")
    cleaned = re.sub(r"-+", "-", cleaned)[:63].strip("-")
    return cleaned or "user-default"


def ensure_namespace_exists(namespace: str, owner: str = "") -> None:
    """Stellt sicher, dass der Namespace im Kubernetes-Cluster existiert."""
    core = core_api()
    try:
        core.read_namespace(namespace)
    except client.ApiException as exc:
        if exc.status == 404:
            ns_meta = client.V1ObjectMeta(
                name=namespace,
                labels={
                    "platform.skip.de/managed-by": "skip-platform",
                    "platform.skip.de/owner": owner_label_value(owner) if owner else "system",
                },
            )
            core.create_namespace(client.V1Namespace(metadata=ns_meta))
        else:
            raise


def get_allowed_namespaces_for_user(user: AuthenticatedUser) -> list[str]:
    """Ermittelt alle Namespaces, für die der Benutzer berechtigt ist (eigener User-Namespace + Gruppen)."""
    personal_ns = user_namespace_name(user.username)
    if "skip-admins" in user.groups:
        all_ns = set(ALLOWED_NAMESPACES)
        all_ns.add(personal_ns)
        return sorted(list(all_ns))

    allowed = {personal_ns}
    for group in user.groups:
        if group in ALLOWED_NAMESPACES:
            allowed.add(group)
    return sorted(list(allowed))


@app.get("/api/me", tags=["Auth"])
def me(user: AuthenticatedUser = Depends(get_current_user)):
    """Gibt das Profil und die Gruppen des aktuell eingeloggten Benutzers zurück."""
    return {
        "username": user.username,
        "email": user.email,
        "groups": user.groups,
        "allowedNamespaces": get_allowed_namespaces_for_user(user),
    }


@app.get("/api/namespaces", tags=["Namespaces"])
def list_namespaces(user: AuthenticatedUser = Depends(get_current_user)):
    """Liefert die Namespaces, in denen der aktuelle Benutzer Apps deployen darf."""
    return {"namespaces": get_allowed_namespaces_for_user(user)}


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
async def deploy(request: DeployRequest, user: AuthenticatedUser = Depends(get_current_user)):
    allowed_namespaces = get_allowed_namespaces_for_user(user)
    if request.namespace not in allowed_namespaces:
        raise HTTPException(
            403,
            f"Keine Berechtigung für Namespace '{request.namespace}'. Erlaubte Namespaces: {allowed_namespaces}",
        )
    if not NAME_RE.fullmatch(request.name):
        raise HTTPException(
            422, "Name: Kleinbuchstaben/Ziffern/Bindestriche, max. 46 Zeichen"
        )

    # Namespace bei Bedarf automatisch anlegen (z. B. user-<username>)
    ensure_namespace_exists(request.namespace, owner=user.username)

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
                OWNER_LABEL: owner_label_value(user.username),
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

    # Automatisch Authentik-Gruppe anlegen und Ersteller als Mitglied hinzufügen
    await authentik.add_user_to_app_group(request.namespace, request.name, user.username)

    return {
        "template": request.template,
        "namespace": request.namespace,
        "name": request.name,
    }


def summarize(template: str, instance: dict) -> dict:
    status = instance.get("status", {}) or {}
    state = status.get("state") or instance.get("spec", {}).get("state")
    conditions = status.get("conditions", []) or []

    # Prüfen, ob eine echte Fehler-Condition vorliegt
    failing_conditions = [
        c
        for c in conditions
        if (c.get("status") == "False" and c.get("type") in ("Failed", "Error"))
        or (
            c.get("type") == "Ready"
            and c.get("status") == "False"
            and c.get("reason") not in ("Progressing", "Reconciling", "Pending", "Creating", None, "")
        )
    ]

    if state == "Failed" or failing_conditions:
        phase = "Failed"
        message = failing_conditions[0].get("message") if failing_conditions else "Deployment fehlgeschlagen"
    elif (
        status.get("availableReplicas")
        or state == "Active"
        or (conditions and any(c.get("type") == "Ready" and c.get("status") == "True" for c in conditions))
    ):
        phase = "Running"
        message = None
    else:
        phase = "Deploying"
        message = "Ressourcen werden initialisiert..."

    return {
        "template": template,
        "name": instance["metadata"]["name"],
        "namespace": instance["metadata"]["namespace"],
        "phase": phase,
        "message": message,
        "status": status,
    }


async def authorize_app_access(
    instance: dict, user: AuthenticatedUser, require_owner: bool = False
) -> tuple[bool, str]:
    """
    Prüft Benutzerberechtigung auf eine App:
    - Admin (skip-admins) oder Ersteller (Owner-Label): Vollzugriff
    - Mitglied der Authentik-App-Gruppe: Lesezugriff
    """
    owner = instance["metadata"].get("labels", {}).get(OWNER_LABEL, "")
    user_owner_val = owner_label_value(user.username)
    is_owner = (owner == user_owner_val) or ("skip-admins" in user.groups)

    if is_owner:
        return True, owner

    if require_owner:
        raise HTTPException(403, "Diese Aktion erfordert Besitzer- oder Administrator-Rechte.")

    ns = instance["metadata"]["namespace"]
    name = instance["metadata"]["name"]
    members = await authentik.get_app_group_members(ns, name)
    member_usernames = [m["username"] for m in members]
    if user.username in member_usernames:
        return False, owner

    raise HTTPException(403, "Keine Zugriffsberechtigung für diese App.")


@app.get("/api/apps", tags=["Applications"])
async def my_apps(user: AuthenticatedUser = Depends(get_current_user)):
    result = []
    objects = custom_objects()
    is_admin = "skip-admins" in user.groups
    user_owner_val = owner_label_value(user.username)

    for template in objects.list_cluster_custom_object(**CATALOG)["items"]:
        template_name = template["metadata"]["name"]
        try:
            _, _, version, plural = instance_api(template_name)
        except HTTPException:
            continue

        all_instances = objects.list_cluster_custom_object(INSTANCE_GROUP, version, plural).get("items", [])
        for item in all_instances:
            item_owner = item["metadata"].get("labels", {}).get(OWNER_LABEL, "")
            ns = item["metadata"]["namespace"]
            name = item["metadata"]["name"]

            is_owner = (item_owner == user_owner_val) or is_admin
            is_member = False

            if not is_owner:
                members = await authentik.get_app_group_members(ns, name)
                if any(m.get("username") == user.username for m in members):
                    is_member = True

            if is_owner or is_member:
                summary = summarize(template_name, item)
                summary["isOwner"] = is_owner
                summary["owner"] = item_owner
                result.append(summary)
    return result


@app.get("/api/apps/{template}/{namespace}/{name}", tags=["Applications"])
async def app_status(
    template: str, namespace: str, name: str, user: AuthenticatedUser = Depends(get_current_user)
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
    is_owner, owner = await authorize_app_access(instance, user, require_owner=False)
    summary = summarize(template, instance)
    summary["isOwner"] = is_owner
    summary["owner"] = owner
    return summary


@app.delete(
    "/api/apps/{template}/{namespace}/{name}",
    status_code=204,
    tags=["Applications"],
)
async def delete_app(
    template: str, namespace: str, name: str, user: AuthenticatedUser = Depends(get_current_user)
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
    await authorize_app_access(instance, user, require_owner=True)
    custom_objects().delete_namespaced_custom_object(
        INSTANCE_GROUP, version, namespace, plural, name
    )
    # Zugehörige Authentik-Gruppe aufräumen
    await authentik.delete_app_group(namespace, name)
    return Response(status_code=204)


# --- Member & Sharing Management ---

class AddMemberRequest(BaseModel):
    username: str


@app.get("/api/apps/{template}/{namespace}/{name}/members", tags=["Applications"])
async def list_app_members(
    template: str, namespace: str, name: str, user: AuthenticatedUser = Depends(get_current_user)
):
    """Gibt die Liste aller zugewiesenen Mitglieder der App zurück."""
    _, _, version, plural = instance_api(template)
    try:
        instance = custom_objects().get_namespaced_custom_object(
            INSTANCE_GROUP, version, namespace, plural, name
        )
    except client.ApiException as exc:
        if exc.status == 404:
            raise HTTPException(404, "App nicht gefunden") from exc
        raise
    is_owner, owner = await authorize_app_access(instance, user, require_owner=False)
    members = await authentik.get_app_group_members(namespace, name)
    return {
        "namespace": namespace,
        "name": name,
        "owner": owner,
        "isOwner": is_owner,
        "members": members,
    }


@app.post("/api/apps/{template}/{namespace}/{name}/members", tags=["Applications"])
async def add_app_member(
    template: str,
    namespace: str,
    name: str,
    body: AddMemberRequest,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Fügt einen Benutzer zur App-Gruppe in Authentik hinzu (nur für Owner/Admin)."""
    _, _, version, plural = instance_api(template)
    try:
        instance = custom_objects().get_namespaced_custom_object(
            INSTANCE_GROUP, version, namespace, plural, name
        )
    except client.ApiException as exc:
        if exc.status == 404:
            raise HTTPException(404, "App nicht gefunden") from exc
        raise
    await authorize_app_access(instance, user, require_owner=True)
    success = await authentik.add_user_to_app_group(namespace, name, body.username)
    if not success:
        raise HTTPException(400, f"Benutzer '{body.username}' konnte nicht hinzugefügt werden.")
    members = await authentik.get_app_group_members(namespace, name)
    return {"status": "ok", "members": members}


@app.delete("/api/apps/{template}/{namespace}/{name}/members/{username}", tags=["Applications"])
async def remove_app_member(
    template: str,
    namespace: str,
    name: str,
    username: str,
    user: AuthenticatedUser = Depends(get_current_user),
):
    """Entfernt einen Benutzer aus der App-Gruppe in Authentik (nur für Owner/Admin)."""
    _, _, version, plural = instance_api(template)
    try:
        instance = custom_objects().get_namespaced_custom_object(
            INSTANCE_GROUP, version, namespace, plural, name
        )
    except client.ApiException as exc:
        if exc.status == 404:
            raise HTTPException(404, "App nicht gefunden") from exc
        raise
    await authorize_app_access(instance, user, require_owner=True)
    owner = instance["metadata"].get("labels", {}).get(OWNER_LABEL)
    if owner == owner_label_value(username):
        raise HTTPException(400, "Der Besitzer der App kann nicht als Mitglied entfernt werden.")
    success = await authentik.remove_user_from_app_group(namespace, name, username)
    if not success:
        raise HTTPException(400, f"Benutzer '{username}' konnte nicht entfernt werden.")
    return {"status": "ok"}


@app.get("/api/users", tags=["Users"])
async def search_users(query: str = Query(default=""), _: AuthenticatedUser = Depends(get_current_user)):
    """Sucht aktive Benutzer in Authentik zur Autovervollständigung."""
    users = await authentik.search_users(query)
    return {"users": users}
