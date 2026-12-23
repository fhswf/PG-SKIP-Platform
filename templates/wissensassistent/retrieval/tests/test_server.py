import pytest
import server
from fastapi import HTTPException
from fastapi.testclient import TestClient
from llama_index.core import MockEmbedding, VectorStoreIndex
from llama_index.core.llms import MockLLM
from llama_index.core.schema import TextNode



@pytest.fixture
def client(monkeypatch, tmp_path):
    # Keep the local config.yaml and .env out of the tests.
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CONFIG_FILE", raising=False)
    config = server.RetrievalConfig(
        embedding={"provider": "litellm", "model": "e"},
        llm={"provider": "litellm", "model": "m"},
        vector_store={"qdrant": {"url": "http://unused"}},
        retrieval={"system_prompt": "Sei freundlich."},
    )
    monkeypatch.setattr(server.state, "config", config, raising=False)
    monkeypatch.setattr(server.state, "llm", MockLLM(), raising=False)
    monkeypatch.setattr(server.state, "index", None)
    return TestClient(server.app)  # without lifespan


QUESTION = {
    "messages": [
        {"role": "system", "content": "Vom Client."},
        {"role": "user", "content": "Wo?"},
    ]
}


def test_index_is_opened_once_it_exists(client, monkeypatch):
    opened = []
    index = VectorStoreIndex(
        [TextNode(text="Raum 4711")], embed_model=MockEmbedding(embed_dim=4)
    )
    monkeypatch.setattr(server, "create_index", lambda c: opened.append(1) or index)

    monkeypatch.setattr(server, "collection_exists", lambda c: False)
    assert client.post("/v1/chat/completions", json=QUESTION).status_code == 503
    assert not opened

    monkeypatch.setattr(server, "collection_exists", lambda c: True)
    for _ in range(2):
        assert client.post("/v1/chat/completions", json=QUESTION).status_code == 200
    assert opened == [1]


def test_configured_prompt_comes_before_client_prompt(client, monkeypatch):
    index = VectorStoreIndex([], embed_model=MockEmbedding(embed_dim=4))
    monkeypatch.setattr(server.state, "index", index)
    messages = [server.Message(**item) for item in QUESTION["messages"]]
    engine, question = server.build_chat_engine(messages)
    assert question == "Wo?"
    assert engine._system_prompt == "Sei freundlich.\n\nVom Client."


def test_last_message_must_be_from_user(client):
    with pytest.raises(HTTPException):
        server.build_chat_engine([server.Message(role="assistant", content="x")])
