from __future__ import annotations

import copy
import re
import secrets
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any

from kubernetes import client

from templates.errors import TemplateNotFoundError
from templates.service import AbstractTemplateService

from .dtos import DeployRequest, Deployment
from .errors import (
    DeploymentConflictError,
    DeploymentForbiddenError,
    DeploymentNotFoundError,
    InvalidDeploymentError,
)

CATALOG = dict(group="platform.skip.de", version="v1alpha1", plural="apptemplates")
INSTANCE_GROUP = "kro.run"
OWNER_LABEL = "platform.skip.de/owner"
TEMPLATE_LABEL = "platform.skip.de/template"
NAME_RE = re.compile(r"^[a-z0-9]([-a-z0-9]{0,44}[a-z0-9])?$")
CONFIG_REFERENCE_RE = re.compile(r"^\$\{config\.([^}]+)}$")


def owner_label_value(user: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", user)[:63]


class AbstractDeployService(ABC):
    @abstractmethod
    def deploy(self, request: DeployRequest, user: str) -> Deployment:
        raise NotImplementedError

    @abstractmethod
    def list(self, user: str) -> list[Deployment]:
        raise NotImplementedError

    @abstractmethod
    def get(self, template: str, namespace: str, name: str, user: str) -> Deployment:
        raise NotImplementedError

    @abstractmethod
    def delete(self, template: str, namespace: str, name: str, user: str) -> None:
        raise NotImplementedError


class KubernetesDeployService(AbstractDeployService):
    def __init__(
        self,
        template_service: AbstractTemplateService,
        allowed_namespaces: set[str],
        custom_objects: Callable[[], client.CustomObjectsApi] = client.CustomObjectsApi,
        extensions: Callable[[], client.ApiextensionsV1Api] = client.ApiextensionsV1Api,
        core_api: Callable[[], client.CoreV1Api] = client.CoreV1Api,
    ) -> None:
        self.template_service = template_service
        self.allowed_namespaces = allowed_namespaces
        self._custom_objects = custom_objects
        self._extensions = extensions
        self._core_api = core_api

    def deploy(self, request: DeployRequest, user: str) -> Deployment:
        self._validate_request(request)
        details = self.template_service.get(request.template)
        token_plan: list[tuple[str, str, int]] = []

        if details.application:
            kind = "Application"
            spec = self._render_application(
                details.application, details.variants, request.values
            )
            version, plural = self._instance_type(kind)
        else:
            template, version, plural = self._legacy_instance_type(request.template)
            kind = template["spec"]["templateRef"]["kind"]
            spec = dict(request.values)
            for token_secret in (
                template["spec"].get("provisioning", {}).get("tokenSecrets", [])
            ):
                secret_name = f"{request.name}-{token_secret['specField'].lower()[:20]}"
                key = token_secret.get("key", "token")
                spec[token_secret["specField"]] = {"name": secret_name, "key": key}
                token_plan.append(
                    (secret_name, key, int(token_secret.get("lengthBytes", 24)))
                )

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
        objects = self._custom_objects()
        try:
            objects.create_namespaced_custom_object(
                INSTANCE_GROUP,
                version,
                request.namespace,
                plural,
                instance,
                dry_run="All",
            )
            created = objects.create_namespaced_custom_object(
                INSTANCE_GROUP, version, request.namespace, plural, instance
            )
        except client.ApiException as exc:
            if exc.status == 409:
                raise DeploymentConflictError(
                    f"'{request.name}' existiert bereits"
                ) from exc
            raise InvalidDeploymentError(
                f"Validierung fehlgeschlagen: {exc.reason} -- {exc.body}"
            ) from exc

        self._create_secrets(request, created, token_plan)
        return Deployment(
            template=request.template, namespace=request.namespace, name=request.name
        )

    def list(self, user: str) -> list[Deployment]:
        selector = f"{OWNER_LABEL}={owner_label_value(user)}"
        result: list[Deployment] = []
        objects = self._custom_objects()
        seen_types: set[tuple[str, str]] = set()
        for details in self.template_service.list():
            try:
                if self.template_service.get(details.name).application:
                    version, plural = self._instance_type("Application")
                else:
                    _, version, plural = self._legacy_instance_type(details.name)
            except (TemplateNotFoundError, InvalidDeploymentError):
                continue
            if (version, plural) in seen_types:
                continue
            seen_types.add((version, plural))
            items = objects.list_cluster_custom_object(
                INSTANCE_GROUP, version, plural, label_selector=selector
            )["items"]
            for item in items:
                template = (
                    item.get("metadata", {}).get("labels", {}).get(TEMPLATE_LABEL)
                )
                if template:
                    result.append(self._summarize(template, item))
        return result

    def get(self, template: str, namespace: str, name: str, user: str) -> Deployment:
        version, plural = self._type_for_template(template)
        try:
            instance = self._custom_objects().get_namespaced_custom_object(
                INSTANCE_GROUP, version, namespace, plural, name
            )
        except client.ApiException as exc:
            if exc.status == 404:
                raise DeploymentNotFoundError("App nicht gefunden") from exc
            raise
        self._authorize(instance, user)
        return self._summarize(template, instance)

    def delete(self, template: str, namespace: str, name: str, user: str) -> None:
        version, plural = self._type_for_template(template)
        self.get(template, namespace, name, user)
        self._custom_objects().delete_namespaced_custom_object(
            INSTANCE_GROUP, version, namespace, plural, name
        )

    def _validate_request(self, request: DeployRequest) -> None:
        if request.namespace not in self.allowed_namespaces:
            raise DeploymentForbiddenError(
                f"Namespace '{request.namespace}' nicht erlaubt"
            )
        if not NAME_RE.fullmatch(request.name):
            raise InvalidDeploymentError(
                "Name: Kleinbuchstaben/Ziffern/Bindestriche, max. 46 Zeichen"
            )

    def _render_application(
        self,
        application: dict[str, Any],
        variants: dict[str, Any],
        values: dict[str, Any],
    ) -> dict[str, Any]:
        def render(value: Any, field_name: str | None = None) -> Any:
            if isinstance(value, str):
                match = CONFIG_REFERENCE_RE.fullmatch(value)
                if match:
                    key = match.group(1)
                    if key not in values:
                        raise InvalidDeploymentError(
                            f"Konfigurationswert '{key}' fehlt"
                        )
                    return values[key]
                return value
            if isinstance(value, list):
                return [render(item) for item in value]
            if isinstance(value, dict):
                if set(value) == {"variantRef"}:
                    variant = render(value["variantRef"])
                    try:
                        return copy.deepcopy(variants[str(variant)][field_name])
                    except (KeyError, TypeError) as exc:
                        raise InvalidDeploymentError(
                            f"Unbekannte Variante '{variant}' fuer '{field_name}'"
                        ) from exc
                return {key: render(item, key) for key, item in value.items()}
            return value

        return render(application)

    def _type_for_template(self, template: str) -> tuple[str, str]:
        details = self.template_service.get(template)
        if details.application:
            return self._instance_type("Application")
        _, version, plural = self._legacy_instance_type(template)
        return version, plural

    def _legacy_instance_type(self, template_name: str) -> tuple[dict, str, str]:
        try:
            template = self._custom_objects().get_cluster_custom_object(
                **CATALOG, name=template_name
            )
        except client.ApiException as exc:
            if exc.status == 404:
                raise InvalidDeploymentError(
                    f"Template '{template_name}' nicht im Cluster-Katalog"
                ) from exc
            raise
        kind = template["spec"]["templateRef"]["kind"]
        version, plural = self._instance_type(kind)
        return template, version, plural

    def _instance_type(self, kind: str) -> tuple[str, str]:
        for crd in self._extensions().list_custom_resource_definition().items:
            if crd.spec.group == INSTANCE_GROUP and crd.spec.names.kind == kind:
                version = next(item.name for item in crd.spec.versions if item.served)
                return version, crd.spec.names.plural
        raise InvalidDeploymentError(
            f"Keine CRD fuer Kind '{kind}' -- RGD nicht angewendet oder nicht Active?"
        )

    def _authorize(self, instance: dict, user: str) -> None:
        owner = instance["metadata"].get("labels", {}).get(OWNER_LABEL)
        if owner != owner_label_value(user):
            raise DeploymentForbiddenError("Nicht deine App")

    def _create_secrets(
        self,
        request: DeployRequest,
        created: dict,
        token_plan: list[tuple[str, str, int]],
    ) -> None:
        owner_reference = client.V1OwnerReference(
            api_version=created["apiVersion"],
            kind=created["kind"],
            name=created["metadata"]["name"],
            uid=created["metadata"]["uid"],
        )
        for secret_name, key, length in token_plan:
            self._core_api().create_namespaced_secret(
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

    @staticmethod
    def _summarize(template: str, instance: dict) -> Deployment:
        status = instance.get("status", {}) or {}
        conditions = status.get("conditions", []) or []
        failing = [
            condition
            for condition in conditions
            if condition.get("status") not in (None, "True")
        ]
        replicas = status.get("availableReplicas", status.get("readyReplicas"))
        phase = "Running" if replicas else "Failed" if failing else "Deploying"
        return Deployment(
            template=template,
            name=instance["metadata"]["name"],
            namespace=instance["metadata"]["namespace"],
            phase=phase,
            message=failing[0].get("message") if failing else None,
            status=status,
        )
