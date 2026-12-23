from ..models import CapabilityClaimSpec, ClaimContext, ReconcileResult
from .gateway import GatewayClient
from .models import HTTPExposureParameters

DEFAULT_PORTS = {"http": 80, "https": 443}


class HTTPExposureProvider:

    def __init__(
        self,
        gateway_client: GatewayClient,
        base_domain: str,
        scheme: str = "https",
        public_port: int | None = None,
    ):
        self.gateway = gateway_client
        self.base_domain = base_domain
        self.scheme = scheme
        # Oeffentlicher Port des Ingress-Controllers, z. B. 8080 lokal (k3d)
        self.public_port = public_port

    async def reconcile(
        self,
        context: ClaimContext,
        spec: CapabilityClaimSpec,
    ) -> ReconcileResult:

        params = HTTPExposureParameters.model_validate(
            spec.parameters
        )

        hostname = (
            f"{params.applicationName}.apps.{self.base_domain}"
        )

        route = await self.gateway.ensure_route(
            name=self._route_name(context),
            namespace=context.namespace,
            hostname=hostname,
            service_name=params.serviceName,
            service_port=params.port,
            access=params.access,
            application_id=params.applicationId,
        )

        if not route.ready:
            return ReconcileResult(ready=False, reason="RoutePending")

        return ReconcileResult(
            ready=True,
            outputs={
                "url": self._url(hostname),
            },
        )

    async def delete(self, context: ClaimContext) -> None:

        await self.gateway.delete_route(
            name=self._route_name(context),
            namespace=context.namespace,
        )

    def _url(self, hostname: str) -> str:
        if self.public_port in (None, DEFAULT_PORTS.get(self.scheme)):
            return f"{self.scheme}://{hostname}"

        return f"{self.scheme}://{hostname}:{self.public_port}"

    @staticmethod
    def _route_name(context: ClaimContext) -> str:
        return f"exposure-{context.uid}"
