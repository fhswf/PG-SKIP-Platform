import logging
import os
import re
from dataclasses import dataclass
from functools import cache

import jwt
import requests
from kubernetes import client, config
from kubernetes.client import ApiException

from skip_capability_sdk import (
    Binding,
    Claim,
    InvalidClaimError,
    SecretRef,
    TransientError,
)

from .client import QdrantClient, QdrantError

CAPABILITY_TYPE = "vector-db"
SECRET_KEY = "api-key"
ENDPOINT_KEY = "endpoint"
# Workloads bilden ihre Collection-Namen als <prefix><name>.
COLLECTION_PREFIX_KEY = "collection-prefix"
MANAGED_BY = "skip-platform"

DISTANCES = ("Cosine", "Dot", "Euclid", "Manhattan")
DEFAULT_DISTANCE = "Cosine"
COLLECTION_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")

logger = logging.getLogger(__name__)


@cache
def core_v1() -> client.CoreV1Api:
    """Lazy konfigurierter CoreV1-Client (erst In-Cluster, dann Kubeconfig als Fallback)."""
    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()

    return client.CoreV1Api()


@dataclass(frozen=True)
class DesiredCollection:
    name: str
    size: int
    distance: str


@dataclass(frozen=True)
class DesiredState:
    """Soll-Zustand der Collections, abgeleitet aus dem Claim."""

    prefix: str
    collections: tuple[DesiredCollection, ...]
    secret_name: str


def ensure_secret(
    *, owner: Claim, name: str, api_key: str, endpoint: str, collection_prefix: str
) -> None:
    """Erstellt oder aktualisiert das Secret mit Token, Endpoint und Collection-Präfix.

    Das Secret gehört dem CapabilityClaim, damit die Garbage Collection es
    zusammen mit dem Claim entfernt.
    """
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
        string_data={
            SECRET_KEY: api_key,
            ENDPOINT_KEY: endpoint,
            COLLECTION_PREFIX_KEY: collection_prefix,
        },
    )

    try:
        core_v1().patch_namespaced_secret(
            name=name, namespace=owner.namespace, body=secret
        )
    except ApiException as e:
        if e.status != 404:
            raise

        core_v1().create_namespaced_secret(namespace=owner.namespace, body=secret)


def build_collection_prefix(*, namespace: str, claim_name: str) -> str:
    """Collection-Namen sind global; `_` kommt in Kubernetes-Namen nicht vor,
    daher kollidieren die Präfixe verschiedener Claims nicht."""
    return f"{namespace}_{claim_name}_"


def build_token(*, api_key: str, collections: list[str]) -> str:
    """Signiert ein JWT (Qdrant JWT-RBAC), das nur die Collections des Claims erlaubt.

    Ohne `exp` und ohne Zeitstempel ist das Token deterministisch: jeder
    Reconcile schreibt dasselbe Token, nach einer Rotation des Master-Keys
    automatisch das neue.
    """
    payload = {
        "access": [{"collection": name, "access": "rw"} for name in collections]
    }

    return jwt.encode(payload, api_key, algorithm="HS256")


class QdrantCapability:
    """Stellt Qdrant-Collections für CapabilityClaims vom Typ `vector-db` bereit."""

    def __init__(
        self,
        qdrant: QdrantClient | None = None,
        public_url: str | None = None,
    ) -> None:
        self._qdrant = qdrant
        self._public_url = public_url

    @property
    def qdrant(self) -> QdrantClient:
        if self._qdrant is None:
            self._qdrant = QdrantClient.from_env()
        return self._qdrant

    @property
    def public_url(self) -> str:
        """Endpunkt für die Workloads; Standard ist die interne Service-URL."""
        if self._public_url is None:
            self._public_url = os.environ.get("QDRANT_PUBLIC_URL", self.qdrant.url)
        return self._public_url

    def initialize(self) -> None:
        """Prüft beim Start, ob Qdrant mit dem konfigurierten Master-Key erreichbar ist."""
        try:
            self.qdrant.check_connection()
        except (QdrantError, requests.RequestException) as exc:
            raise TransientError(f"Cannot connect to Qdrant: {exc}") from exc

        logger.info("Connected to Qdrant at %s", self.qdrant.url)

    def provision(self, claim: Claim) -> Binding:
        """Stellt sicher, dass:

          1. alle Collections des Claims mit passender Konfiguration existieren,
          2. ein auf diese Collections beschränktes JWT im Secret liegt.

        Aus dem Claim entfernte Collections werden nicht gelöscht (kein
        Datenverlust durch Tippfehler); `cleanup` räumt sie mit auf.
        """
        desired = self._desired_state(claim)
        binding = Binding(
            endpoint=self.public_url,
            secret_ref=SecretRef(name=desired.secret_name, key=SECRET_KEY),
        )

        try:
            names = [self._ensure_collection(desired.prefix, c) for c in desired.collections]

            ensure_secret(
                owner=claim,
                name=desired.secret_name,
                api_key=build_token(api_key=self.qdrant.api_key, collections=names),
                endpoint=binding.endpoint,
                collection_prefix=desired.prefix,
            )
        except (QdrantError, requests.RequestException, ApiException) as exc:
            raise TransientError(f"Qdrant provisioning failed: {exc}") from exc

        return binding

    def cleanup(self, claim: Claim) -> None:
        prefix = build_collection_prefix(namespace=claim.namespace, claim_name=claim.name)

        try:
            for name in self.qdrant.list_collections():
                if name.startswith(prefix):
                    self.qdrant.delete_collection(name)
        except (QdrantError, requests.RequestException) as exc:
            raise TransientError(
                f"Could not remove Qdrant collections: {exc}"
            ) from exc

        logger.info(
            "Deleted Qdrant collections for %s/%s", claim.namespace, claim.name
        )

    def _ensure_collection(self, prefix: str, desired: DesiredCollection) -> str:
        """Legt die Collection an, falls sie fehlt; liefert ihren vollen Namen."""
        name = f"{prefix}{desired.name}"
        existing = self.qdrant.get_collection(name)

        if existing is None:
            self.qdrant.create_collection(
                name, size=desired.size, distance=desired.distance
            )
            logger.info("Created Qdrant collection %s", name)
            return name

        vectors = existing.get("config", {}).get("params", {}).get("vectors", {})

        if (vectors.get("size"), vectors.get("distance")) != (
            desired.size,
            desired.distance,
        ):
            # Vektorgröße/Distanz lassen sich nicht ändern, ohne die Daten zu verlieren.
            raise InvalidClaimError(
                f"collection {desired.name!r} exists with size={vectors.get('size')} "
                f"distance={vectors.get('distance')}; delete the claim to recreate it"
            )

        return name

    @staticmethod
    def _desired_state(claim: Claim) -> DesiredState:
        """Leitet den Soll-Zustand aus dem Claim ab und validiert das Spec."""
        collections = claim.properties.get("collections")

        if not isinstance(collections, list) or not collections:
            raise InvalidClaimError(
                "spec.properties.collections must contain at least one collection"
            )

        desired: list[DesiredCollection] = []

        for item in collections:
            if not isinstance(item, dict):
                raise InvalidClaimError(
                    "spec.properties.collections entries must be objects"
                )

            name = item.get("name")
            size = item.get("size")
            distance = item.get("distance", DEFAULT_DISTANCE)

            if not isinstance(name, str) or not COLLECTION_NAME_RE.fullmatch(name):
                raise InvalidClaimError(
                    f"collection name {name!r} must match {COLLECTION_NAME_RE.pattern}"
                )

            if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
                raise InvalidClaimError(
                    f"collection {name!r}: size must be a positive integer"
                )

            if distance not in DISTANCES:
                raise InvalidClaimError(
                    f"collection {name!r}: distance must be one of {', '.join(DISTANCES)}"
                )

            desired.append(DesiredCollection(name=name, size=size, distance=distance))

        names = [item.name for item in desired]

        if len(set(names)) != len(names):
            raise InvalidClaimError(f"duplicate collection names: {names}")

        return DesiredState(
            prefix=build_collection_prefix(
                namespace=claim.namespace, claim_name=claim.name
            ),
            collections=tuple(desired),
            secret_name=f"{claim.name}-credentials",
        )
