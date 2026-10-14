from __future__ import annotations

import base64
import hashlib
import logging
import os
import re
import secrets
from functools import cache
from typing import Any, cast

import requests
from kubernetes import client, config
from kubernetes.client import ApiException

from capabilities import Binding, Claim, SecretRef, TransientError

from .client import AuthentikClient, AuthentikError

CAPABILITY_TYPE = "identity"
MANAGED_BY = "skip-platform"

logger = logging.getLogger(__name__)


@cache
def core_v1() -> client.CoreV1Api:
    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()
    return client.CoreV1Api()


def ensure_secret(
    *,
    owner: Claim,
    name: str,
    data: dict[str, str],
) -> None:
    """Schreibt oder aktualisiert das K8s-Secret mit OwnerReference auf den Claim."""
    owner_reference = client.V1OwnerReference(
        api_version=owner.api_version,
        kind=owner.kind,
        name=owner.name,
        uid=owner.uid,
        controller=True,
        block_owner_deletion=True,
    )

    secret = client.V1Secret(
        metadata=client.V1ObjectMeta(
            name=name,
            namespace=owner.namespace,
            labels={
                "app.kubernetes.io/managed-by": MANAGED_BY,
                "platform.skip.io/capability": CAPABILITY_TYPE,
            },
            owner_references=[owner_reference],
        ),
        type="Opaque",
        string_data=data,
    )

    try:
        core_v1().patch_namespaced_secret(name=name, namespace=owner.namespace, body=secret)
    except ApiException as e:
        if e.status != 404:
            raise
        core_v1().create_namespaced_secret(namespace=owner.namespace, body=secret)


def read_secret_dict(*, namespace: str, name: str) -> dict[str, str]:
    try:
        secret = cast(
            client.V1Secret,
            core_v1().read_namespaced_secret(name=name, namespace=namespace),
        )
    except ApiException as e:
        if e.status == 404:
            return {}
        raise

    result: dict[str, str] = {}
    for k, v in (secret.data or {}).items():
        if v:
            result[k] = base64.b64decode(v).decode("utf-8")
    return result


def make_application_slug(namespace: str, app_name: str) -> str:
    raw = f"skip-app-{namespace}-{app_name}"
    cleaned = re.sub(r"[^a-z0-9-]", "-", raw.lower())
    cleaned = re.sub(r"-+", "-", cleaned).strip("-")
    if len(cleaned) > 50:
        cleaned = cleaned[:39] + "-" + hashlib.sha256(cleaned.encode()).hexdigest()[:10]
    return cleaned


class AuthentikCapability:
    """Stellt OIDC-Identity-Provider & Rollen-Entitlements in Authentik fuer Apps bereit."""

    def __init__(
        self,
        authentik: AuthentikClient | None = None,
        issuer_base_url: str | None = None,
    ) -> None:
        self._authentik = authentik
        self._issuer_base_url = issuer_base_url

    @property
    def authentik(self) -> AuthentikClient:
        if self._authentik is None:
            self._authentik = AuthentikClient.from_env()
        return self._authentik

    @property
    def issuer_base_url(self) -> str:
        if self._issuer_base_url is None:
            env_val = os.environ.get("AUTHENTIK_ISSUER_BASE_URL", "").strip()
            if env_val:
                self._issuer_base_url = env_val.rstrip("/") + "/"
            else:
                oidc_issuer = os.environ.get(
                    "OIDC_ISSUER_URL", "http://auth.apps.localhost:8080/application/o/skip-platform/"
                )
                # Extrahiere http://.../application/o/
                match = re.search(r"^(https?://[^/]+/application/o/)", oidc_issuer)
                if match:
                    self._issuer_base_url = match.group(1)
                else:
                    self._issuer_base_url = "http://auth.apps.localhost:8080/application/o/"
        return self._issuer_base_url

    def provision(self, claim: Claim) -> Binding:
        secret_name = f"{claim.name}-credentials"
        props = claim.properties

        app_name = props.get("app_name") or claim.name.removesuffix("-auth").removesuffix("-identity")
        namespace = claim.namespace
        slug = make_application_slug(namespace, app_name)
        roles = props.get("roles") or ["developer", "user", "viewer"]
        app_url = (props.get("app_url") or "").rstrip("/")

        existing_secret_data = read_secret_dict(namespace=namespace, name=secret_name)
        client_id = existing_secret_data.get("client-id") or secrets.token_urlsafe(24)
        client_secret = existing_secret_data.get("client-secret") or secrets.token_urlsafe(48)

        issuer = f"{self.issuer_base_url}{slug}/"
        provider_name = f"SKIP App: {namespace}/{app_name}"

        # 1. Redirect URIs zusammenstellen
        configured_uris = props.get("redirect_uris") or props.get("redirectUris") or []
        redirect_uris: list[dict[str, Any]] = []

        if configured_uris:
            for item in configured_uris:
                if isinstance(item, str):
                    url_val = item if item.startswith("http") else f"{app_url}/{item.lstrip('/')}"
                    redirect_uris.append({"matching_mode": "strict", "url": url_val})
                elif isinstance(item, dict):
                    redirect_uris.append(item)
        elif app_url:
            # Standard-Callbacks fuer Web-Frameworks
            redirect_uris = [
                {"matching_mode": "strict", "url": f"{app_url}/auth/callback"},
                {"matching_mode": "strict", "url": f"{app_url}/oauth2/callback"},
                {"matching_mode": "strict", "url": f"{app_url}/api/auth/callback"},
                {"matching_mode": "strict", "url": f"{app_url}/login"},
                {"matching_mode": "regex", "url": f"^{re.escape(app_url)}/.*"},
            ]
        else:
            redirect_uris = [{"matching_mode": "regex", "url": "^http://.*"}]

        primary_redirect = redirect_uris[0]["url"] if redirect_uris else ""

        try:
            # 2. Flows & Zertifikat finden
            auth_flow = self.authentik.get_flow_pk("default-provider-authorization-implicit-consent")
            inv_flow = self.authentik.get_flow_pk("default-invalidation-flow")
            signing_key = self.authentik.get_certificate_pk("authentik Self-signed Certificate")

            # 3. Scope Mappings finden
            mappings: list[str] = []
            for sc in ("openid", "email", "profile", "entitlements"):
                pk = self.authentik.get_scope_mapping_pk(sc)
                if pk:
                    mappings.append(pk)
            roles_scope_pk = self.authentik.get_or_create_roles_scope_mapping()
            if roles_scope_pk and roles_scope_pk not in mappings:
                mappings.append(roles_scope_pk)

            # 4. Provider anlegen / aktualisieren
            prov_payload: dict[str, Any] = {
                "name": provider_name,
                "client_type": "confidential",
                "client_id": client_id,
                "client_secret": client_secret,
                "authorization_flow": auth_flow,
                "invalidation_flow": inv_flow,
                "signing_key": signing_key,
                "grant_types": ["authorization_code", "refresh_token", "client_credentials"],
                "property_mappings": mappings,
                "include_claims_in_id_token": True,
                "redirect_uris": redirect_uris,
            }

            provider = self.authentik.get_provider_by_name(provider_name)
            if provider:
                provider = self.authentik.update_provider(provider["pk"], prov_payload)
            else:
                provider = self.authentik.create_provider(prov_payload)

            # 5. Application anlegen / aktualisieren
            app_payload: dict[str, Any] = {
                "name": provider_name,
                "slug": slug,
                "provider": provider["pk"],
                "meta_launch_url": app_url,
                "policy_engine_mode": "any",
            }
            application = self.authentik.get_application(slug)
            if application:
                application = self.authentik.update_application(slug, app_payload)
            else:
                application = self.authentik.create_application(app_payload)

            # 6. Policy-Binding fuer Eltern-Gruppe
            parent_group_name = f"app-{namespace}-{app_name}"
            parent_group = self.authentik.get_group_by_name(parent_group_name)
            if parent_group and application:
                self.authentik.bind_group_to_target(application["pk"], parent_group["pk"], order=0)

            # 7. Application Entitlements fuer Rollen & Bindung an Rollengruppen
            existing_entitlements = self.authentik.list_entitlements(slug)
            ent_map = {e["name"]: e for e in existing_entitlements}

            for role in roles:
                ent = ent_map.get(role)
                if not ent:
                    ent = self.authentik.create_entitlement(application["pk"], role)
                # Binde Rollengruppe app-<ns>-<app>:<role> an dieses Entitlement
                role_group = self.authentik.get_group_by_name(f"app-{namespace}-{app_name}:{role}")
                if role_group and ent and ent.get("pbm_uuid"):
                    self.authentik.bind_group_to_target(ent["pbm_uuid"], role_group["pk"], order=0)

        except (AuthentikError, requests.RequestException) as exc:
            raise TransientError(f"Authentik provisioning failed: {exc}") from exc

        # 8. Secret schreiben
        secret_data = {
            "client-id": client_id,
            "client-secret": client_secret,
            "issuer": issuer,
            "endpoint": issuer,
            "api-key": client_secret,
            "redirect-uri": primary_redirect,
            "roles": ",".join(roles),
        }
        ensure_secret(owner=claim, name=secret_name, data=secret_data)

        logger.info("Successfully provisioned identity capability for %s/%s", namespace, claim.name)

        return Binding(
            endpoint=issuer,
            secret_ref=SecretRef(name=secret_name, key="client-secret"),
        )

    def cleanup(self, claim: Claim) -> None:
        props = claim.properties
        app_name = props.get("app_name") or claim.name.removesuffix("-auth").removesuffix("-identity")
        namespace = claim.namespace
        slug = make_application_slug(namespace, app_name)
        provider_name = f"SKIP App: {namespace}/{app_name}"

        try:
            # 1. Application loeschen (Authentik loescht damit auch zugehoerige Entitlements)
            app = self.authentik.get_application(slug)
            if app:
                self.authentik.delete_application(slug)

            # 2. Provider loeschen
            provider = self.authentik.get_provider_by_name(provider_name)
            if provider:
                self.authentik.delete_provider(provider["pk"])

        except (AuthentikError, requests.RequestException) as exc:
            raise TransientError(f"Authentik cleanup failed: {exc}") from exc

        logger.info("Cleaned up identity capability for %s/%s", namespace, claim.name)
