import asyncio

import pytest
from kubernetes import client
from pydantic import ValidationError

from skip_platform.capabilities.http_exposure.gateway import Route
from skip_platform.capabilities.http_exposure.provider import HTTPExposureProvider
from skip_platform.capabilities.models import CapabilityClaimSpec, ClaimContext
from skip_platform.kubernetes.ingress import IngressGatewayClient

CONTEXT = ClaimContext(name="web", namespace="team", uid="abc", generation=1)
PARAMETERS = {
    "applicationName": "notebook",
    "applicationId": "app-1",
    "serviceName": "notebook",
    "port": 8888,
}


class FakeGateway:
    def __init__(self, ready: bool):
        self.ready = ready
        self.routes: dict[str, dict] = {}

    async def ensure_route(self, *, name, namespace, hostname, **kwargs):
        self.routes[name] = {"namespace": namespace, "hostname": hostname, **kwargs}
        return Route(name=name, hostname=hostname, ready=self.ready)

    async def delete_route(self, *, name, namespace):
        self.routes.pop(name)


def reconcile(gateway, parameters=PARAMETERS, **options):
    provider = HTTPExposureProvider(gateway, base_domain="skip.example", **options)
    spec = CapabilityClaimSpec(capability="http-exposure", parameters=parameters)

    return provider, asyncio.run(provider.reconcile(CONTEXT, spec))


def test_ready_route_has_url():
    gateway = FakeGateway(ready=True)

    provider, result = reconcile(gateway)

    assert result.ready
    assert result.outputs == {"url": "https://notebook.apps.skip.example"}
    assert gateway.routes["exposure-abc"] == {
        "namespace": "team",
        "hostname": "notebook.apps.skip.example",
        "service_name": "notebook",
        "service_port": 8888,
        "access": "public",
        "application_id": "app-1",
    }

    asyncio.run(provider.delete(CONTEXT))
    assert gateway.routes == {}


def test_pending_route():
    _, result = reconcile(FakeGateway(ready=False))

    assert not result.ready
    assert result.reason == "RoutePending"
    assert result.outputs == {}


@pytest.mark.parametrize(
    "change",
    [{"access": "authenticated"}, {"applicationName": "Not_A_Label"}, {"port": 0}],
)
def test_invalid_parameters(change):
    with pytest.raises(ValidationError):
        reconcile(FakeGateway(ready=True), {**PARAMETERS, **change})


def test_ingress_manifest():
    ingress = IngressGatewayClient(ingress_class="traefik").build_ingress(
        name="exposure-abc",
        hostname="notebook.apps.skip.example",
        service_name="notebook",
        service_port=8888,
        access="public",
        application_id="app-1",
    )
    rule = ingress.spec.rules[0]
    backend = rule.http.paths[0].backend.service

    assert ingress.spec.ingress_class_name == "traefik"
    assert ingress.metadata.labels["platform.skip.io/application-id"] == "app-1"
    assert rule.host == "notebook.apps.skip.example"
    assert (backend.name, backend.port.number) == ("notebook", 8888)


@pytest.mark.parametrize(
    ("status", "ready"),
    [
        (None, False),
        (client.V1IngressStatus(load_balancer=client.V1IngressLoadBalancerStatus()), False),
        (
            client.V1IngressStatus(
                load_balancer=client.V1IngressLoadBalancerStatus(
                    ingress=[client.V1IngressLoadBalancerIngress(ip="10.0.0.1")]
                )
            ),
            True,
        ),
    ],
)
def test_ingress_ready(status, ready):
    assert IngressGatewayClient.is_ready(client.V1Ingress(status=status)) is ready


@pytest.mark.parametrize(
    ("scheme", "port", "url"),
    [
        ("http", 8080, "http://notebook.apps.skip.example:8080"),
        ("http", 80, "http://notebook.apps.skip.example"),
        ("https", 443, "https://notebook.apps.skip.example"),
    ],
)
def test_url_contains_non_default_port(scheme, port, url):
    _, result = reconcile(FakeGateway(ready=True), scheme=scheme, public_port=port)

    assert result.outputs == {"url": url}
