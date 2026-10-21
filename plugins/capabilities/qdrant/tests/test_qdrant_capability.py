import jwt
import pytest
import requests

import skip_capability_qdrant.capability as capability_module
from skip_capability_qdrant import QdrantCapability, QdrantError
from skip_capability_sdk import Claim, InvalidClaimError, TransientError

API_KEY = "master-key-for-tests-0123456789abcdef"


def make_claim(properties) -> Claim:
    return Claim(
        name="my-vectors",
        namespace="cap-test",
        uid="0000-uid",
        api_version="platform.skip.io/v1alpha1",
        kind="CapabilityClaim",
        spec={"type": "vector-db", "properties": properties},
    )


def test_desired_state_from_claim():
    desired = QdrantCapability._desired_state(
        make_claim({"collections": [{"name": "docs", "size": 768}]})
    )

    assert desired.prefix == "cap-test_my-vectors_"
    assert desired.secret_name == "my-vectors-credentials"
    assert [(c.name, c.size, c.distance) for c in desired.collections] == [
        ("docs", 768, "Cosine")
    ]


@pytest.mark.parametrize(
    "collections",
    [
        None,
        [],
        "docs",
        ["docs"],
        [{"size": 4}],
        [{"name": "Docs", "size": 4}],
        [{"name": "docs_1", "size": 4}],
        [{"name": "docs"}],
        [{"name": "docs", "size": 0}],
        [{"name": "docs", "size": "4"}],
        [{"name": "docs", "size": True}],
        [{"name": "docs", "size": 4, "distance": "cosine"}],
        [{"name": "docs", "size": 4}, {"name": "docs", "size": 8}],
    ],
)
def test_desired_state_rejects_invalid_collections(collections):
    with pytest.raises(InvalidClaimError):
        QdrantCapability._desired_state(make_claim({"collections": collections}))


class FakeQdrant:
    url = "http://qdrant.test:6333"
    api_key = API_KEY

    def __init__(self, collections=None, error: Exception | None = None):
        self.collections = dict(collections or {})
        self.error = error
        self.created: list[str] = []
        self.deleted: list[str] = []

    def check_connection(self):
        if self.error:
            raise self.error

    def list_collections(self):
        return list(self.collections)

    def get_collection(self, name):
        if self.error:
            raise self.error
        vectors = self.collections.get(name)
        if vectors is None:
            return None
        return {"config": {"params": {"vectors": vectors}}}

    def create_collection(self, name, *, size, distance):
        self.collections[name] = {"size": size, "distance": distance}
        self.created.append(name)

    def delete_collection(self, name):
        self.collections.pop(name, None)
        self.deleted.append(name)


@pytest.fixture
def secrets(monkeypatch):
    written: list[dict] = []
    monkeypatch.setattr(
        capability_module, "ensure_secret", lambda **kwargs: written.append(kwargs)
    )
    return written


def test_provision_creates_collections_and_scoped_token(secrets):
    qdrant = FakeQdrant(
        {"cap-test_my-vectors_docs": {"size": 768, "distance": "Cosine"}}
    )
    capability = QdrantCapability(qdrant=qdrant)  # type: ignore[arg-type]
    claim = make_claim(
        {
            "collections": [
                {"name": "docs", "size": 768},
                {"name": "images", "size": 512, "distance": "Dot"},
            ]
        }
    )

    binding = capability.provision(claim)

    assert binding.endpoint == "http://qdrant.test:6333"
    assert binding.secret_ref.name == "my-vectors-credentials"
    assert binding.secret_ref.key == "api-key"
    assert qdrant.created == ["cap-test_my-vectors_images"]

    [secret] = secrets
    assert secret["name"] == "my-vectors-credentials"
    assert secret["collection_prefix"] == "cap-test_my-vectors_"
    assert jwt.decode(secret["api_key"], API_KEY, algorithms=["HS256"]) == {
        "access": [
            {"collection": "cap-test_my-vectors_docs", "access": "rw"},
            {"collection": "cap-test_my-vectors_images", "access": "rw"},
        ]
    }


def test_provision_token_is_stable(secrets):
    capability = QdrantCapability(qdrant=FakeQdrant())  # type: ignore[arg-type]
    claim = make_claim({"collections": [{"name": "docs", "size": 4}]})

    capability.provision(claim)
    capability.provision(claim)

    assert secrets[0]["api_key"] == secrets[1]["api_key"]


def test_provision_rejects_changed_vector_config(secrets):
    qdrant = FakeQdrant({"cap-test_my-vectors_docs": {"size": 4, "distance": "Dot"}})
    capability = QdrantCapability(qdrant=qdrant)  # type: ignore[arg-type]

    with pytest.raises(InvalidClaimError, match="delete the claim"):
        capability.provision(make_claim({"collections": [{"name": "docs", "size": 4}]}))

    assert secrets == []


def test_provision_reports_unreachable_qdrant(secrets):
    qdrant = FakeQdrant(error=requests.ConnectionError("refused"))
    capability = QdrantCapability(qdrant=qdrant)  # type: ignore[arg-type]

    with pytest.raises(TransientError, match="Qdrant provisioning failed"):
        capability.provision(make_claim({"collections": [{"name": "docs", "size": 4}]}))


def test_cleanup_deletes_only_claim_collections():
    qdrant = FakeQdrant(
        {
            "cap-test_my-vectors_docs": {},
            "cap-test_my-vectors_old": {},
            "cap-test_my-vectors-2_docs": {},
            "other_my-vectors_docs": {},
        }
    )

    QdrantCapability(qdrant=qdrant).cleanup(make_claim({}))  # type: ignore[arg-type]

    assert qdrant.deleted == ["cap-test_my-vectors_docs", "cap-test_my-vectors_old"]


def test_initialize_checks_connection():
    QdrantCapability(qdrant=FakeQdrant()).initialize()  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "error",
    [QdrantError("HTTP 401"), requests.ConnectionError("refused")],
)
def test_initialize_reports_unreachable_qdrant(error):
    capability = QdrantCapability(qdrant=FakeQdrant(error=error))  # type: ignore[arg-type]

    with pytest.raises(TransientError, match="Cannot connect to Qdrant"):
        capability.initialize()


def test_initialize_without_api_key(monkeypatch):
    monkeypatch.delenv("QDRANT_API_KEY", raising=False)

    with pytest.raises(TransientError, match="QDRANT_API_KEY"):
        QdrantCapability().initialize()
