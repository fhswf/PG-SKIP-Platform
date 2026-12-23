import asyncio

from kubernetes import client
from kubernetes.client import ApiException

from ..capabilities.http_exposure.gateway import Route
from .client import MANAGED_BY, networking_v1

APPLICATION_ID_LABEL = "platform.skip.io/application-id"
ACCESS_ANNOTATION = "platform.skip.io/access"


class IngressGatewayClient:
    """Routen als Kubernetes-Ingress, ausgeliefert von Traefik."""

    def __init__(self, ingress_class: str | None = None) -> None:
        self.ingress_class = ingress_class

    async def ensure_route(
        self,
        *,
        name: str,
        namespace: str,
        hostname: str,
        service_name: str,
        service_port: int,
        access: str,
        application_id: str,
    ) -> Route:

        body = self.build_ingress(
            name=name,
            hostname=hostname,
            service_name=service_name,
            service_port=service_port,
            access=access,
            application_id=application_id,
        )

        ingress = await asyncio.to_thread(self._apply, namespace, body)

        return Route(name=name, hostname=hostname, ready=self.is_ready(ingress))

    async def delete_route(self, *, name: str, namespace: str) -> None:
        await asyncio.to_thread(self._delete, name, namespace)

    def build_ingress(
        self,
        *,
        name: str,
        hostname: str,
        service_name: str,
        service_port: int,
        access: str,
        application_id: str,
    ) -> client.V1Ingress:

        backend = client.V1IngressBackend(
            service=client.V1IngressServiceBackend(
                name=service_name,
                port=client.V1ServiceBackendPort(number=service_port),
            )
        )

        return client.V1Ingress(
            metadata=client.V1ObjectMeta(
                name=name,
                labels={
                    "app.kubernetes.io/managed-by": MANAGED_BY,
                    "platform.skip.io/capability": "http-exposure",
                    APPLICATION_ID_LABEL: application_id,
                },
                annotations={ACCESS_ANNOTATION: access},
            ),
            spec=client.V1IngressSpec(
                ingress_class_name=self.ingress_class,
                rules=[
                    client.V1IngressRule(
                        host=hostname,
                        http=client.V1HTTPIngressRuleValue(
                            paths=[
                                client.V1HTTPIngressPath(
                                    path="/",
                                    path_type="Prefix",
                                    backend=backend,
                                )
                            ]
                        ),
                    )
                ],
            ),
        )

    @staticmethod
    def is_ready(ingress: client.V1Ingress) -> bool:
        """Traefik trägt seine Adresse in den Status ein, sobald es die Route ausliefert."""
        status = ingress.status
        load_balancer = status.load_balancer if status else None

        return bool(load_balancer and load_balancer.ingress)

    @staticmethod
    def _apply(namespace: str, body: client.V1Ingress) -> client.V1Ingress:
        api = networking_v1()
        name = body.metadata.name

        try:
            return api.replace_namespaced_ingress(
                name=name, namespace=namespace, body=body
            )
        except ApiException as e:
            if e.status != 404:
                raise

        return api.create_namespaced_ingress(namespace=namespace, body=body)

    @staticmethod
    def _delete(name: str, namespace: str) -> None:
        try:
            networking_v1().delete_namespaced_ingress(name=name, namespace=namespace)
        except ApiException as e:
            if e.status != 404:
                raise
