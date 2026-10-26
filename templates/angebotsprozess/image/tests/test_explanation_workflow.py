"""Price explanations are cached by quote inputs and generated off the GET path."""
from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time

from fastapi.testclient import TestClient
import pytest

from app.intelligence.analysis import heuristic_requirements
from app.calculation.selection import calculation_context
from app.config import Settings
from app.db import now
from app.intelligence.workflow import explanation_state, produce_explanation, queue_explanation
from app.documents.extraction import extract_text
from app.main import create_app
from test_structured_workflow import ROOT, upload_foundations


@pytest.fixture
def example(tmp_path, monkeypatch):
    # Keep the real HTTP application, SQLite and workbook calculation. Pausing
    # only its consumer makes queue assertions deterministic, without sleeps.
    original_start = threading.Thread.start
    original_join = threading.Thread.join

    def start(thread, *args, **kwargs):
        if thread.name != "analysis-worker":
            return original_start(thread, *args, **kwargs)

    def join(thread, *args, **kwargs):
        if thread.name != "analysis-worker":
            return original_join(thread, *args, **kwargs)

    monkeypatch.setattr(threading.Thread, "start", start)
    monkeypatch.setattr(threading.Thread, "join", join)
    settings = Settings(tmp_path, tmp_path / "test.db", 2 * 1024 * 1024, "alice",
                        "http://unused", "", "unused", litellm_enabled=False)
    with TestClient(create_app(settings)) as client:
        upload_foundations(client)
        created = client.post("/processes", data={
            "customer": "Demo Gehäusetechnik GmbH", "project_name": "Spannvorrichtung",
            "offer_number": "EXPLAIN-001", "requested_delivery": "2026-12-15",
        }, follow_redirects=False)
        assert created.status_code == 303
        url = created.headers["location"]
        pid = int(url.rsplit("/", 1)[-1])
        database = client.app.state.database
        for path in (ROOT / "Extern").iterdir():
            assert client.post(url + "/documents", files={"file": (path.name, path.read_bytes())},
                               follow_redirects=False).status_code == 303
        with database.connect() as connection:
            rows = connection.execute("SELECT * FROM documents WHERE process_id=? ORDER BY id", (pid,)).fetchall()
            documents = []
            for row in rows:
                text = extract_text(settings.data_dir / "uploads" / row["stored_name"])
                connection.execute("UPDATE documents SET extraction_status='extrahiert',extracted_text=? WHERE id=?",
                                   (text, row["id"]))
                documents.append({"id": row["id"], "name": row["original_name"], "text": text})
            stamp = now()
            for requirement in heuristic_requirements(documents):
                connection.execute(
                    "INSERT INTO requirements(process_id,document_id,category,requirement_text,source_locator,confidence,kind,approved,created_at,updated_at) "
                    "VALUES(?,?,?,?,?,?,?,1,?,?)",
                    (pid, requirement["document_id"], requirement["category"], requirement["text"],
                     requirement["source_locator"], requirement["confidence"], requirement["kind"], stamp, stamp),
                )
            connection.execute("UPDATE offer_processes SET status='Anforderungen freigegeben',created_at='2026-10-14T12:00:00+00:00' WHERE id=?", (pid,))
        assert client.post(url + "/generate", follow_redirects=False).status_code == 303
        value = {"client": client, "database": database, "settings": settings, "pid": pid, "url": url}
        assert quote_context(value)["calculation"]["complete"]
        # Each test starts before any explanation has been requested.
        with database.connect() as connection:
            connection.execute("DELETE FROM jobs WHERE process_id=? AND job_type='price_explanation'", (pid,))
            connection.execute("DELETE FROM price_explanations WHERE process_id=?", (pid,))
        yield value


def quote_context(example):
    with example["database"].connect() as connection:
        return calculation_context(connection, example["pid"], "alice", "EUR")


def state(example):
    with example["database"].connect() as connection:
        context = calculation_context(connection, example["pid"], "alice", "EUR")
        return explanation_state(connection, example["pid"], context)


def jobs(example):
    with example["database"].connect() as connection:
        return [dict(row) for row in connection.execute(
            "SELECT * FROM jobs WHERE process_id=? AND job_type='price_explanation' ORDER BY id", (example["pid"],))]


def set_quantity(example, quantity):
    with example["database"].connect() as connection:
        config = json.loads(connection.execute("SELECT config FROM structured_quotes WHERE process_id=?", (example["pid"],)).fetchone()[0])
        config["selections"][0]["menge"] = str(quantity)
        connection.execute("UPDATE structured_quotes SET config=? WHERE process_id=?", (json.dumps(config), example["pid"]))


def explanation(price="1749.60"):
    return {"mode": "LiteLLM", "summary": "Ein nachvollziehbarer Preis aus Material und Arbeit.",
            "steps": [{"id": "final", "title": "Angebotspreis netto", "text": "Die Kosten werden addiert.",
                       "formula": price + " EUR"}], "warning": None}


def test_cache_is_reused_only_for_unchanged_calculation_fingerprint(example, monkeypatch):
    calls = []

    def explain(settings, calculation, config):
        calls.append(str(calculation["sales_price"]))
        return explanation(calls[-1])

    monkeypatch.setattr('app.intelligence.explanation.generate_explanation', explain)
    assert produce_explanation(example["database"], example["settings"], example["pid"], "alice")
    fingerprint = quote_context(example)["calculation_fingerprint"]
    assert state(example)["price_explanation"] == explanation()
    assert not queue_explanation(example["database"], example["pid"], "alice")
    assert produce_explanation(example["database"], example["settings"], example["pid"], "alice")
    assert calls == ["1749.60"]
    set_quantity(example, "2")
    assert quote_context(example)["calculation_fingerprint"] != fingerprint
    assert state(example)["price_explanation"] is None
    assert produce_explanation(example["database"], example["settings"], example["pid"], "alice")
    assert calls == ["1749.60", "3139.20"]
    assert state(example)["price_explanation"] == explanation("3139.20")


def test_get_and_status_never_request_a_model_or_queue_work(example, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("A GET must not generate a price explanation")

    monkeypatch.setattr('app.intelligence.explanation.generate_explanation', unexpected)
    for _ in range(2):
        assert example["client"].get(example["url"]).status_code == 200
        assert example["client"].get(example["url"] + "/status").status_code == 200
    assert jobs(example) == []


def test_explicit_explain_post_only_queues_and_reports_pending(example, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("The request handler must not call the model")

    monkeypatch.setattr('app.intelligence.explanation.generate_explanation', unexpected)
    response = example["client"].post(example["url"] + "/calculation/explain", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == example["url"] + "#calculation"
    assert [job["status"] for job in jobs(example)] == ["queued"]
    assert state(example) == {"price_explanation": None, "price_explanation_pending": True}
    assert "Die Preisberechnung wird erläutert" in example["client"].get(example["url"]).text


def test_other_owner_get_and_explain_are_404_and_preserve_the_owner_cache(example, monkeypatch):
    monkeypatch.setattr('app.intelligence.explanation.generate_explanation', lambda *args: explanation())
    assert produce_explanation(example["database"], example["settings"], example["pid"], "alice")
    client, url = example["client"], example["url"]
    assert client.get(url, headers={"X-User": "bob"}).status_code == 404
    assert client.post(url + "/calculation/explain", headers={"X-User": "bob"}, follow_redirects=False).status_code == 404
    assert state(example)["price_explanation"] == explanation()
    assert jobs(example) == []
    assert not queue_explanation(example["database"], example["pid"], "bob")


def test_parallel_explain_posts_deduplicate_pending_job(example, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Only the worker may call the model")

    monkeypatch.setattr('app.intelligence.explanation.generate_explanation', unexpected)

    def request(_):
        return example["client"].post(example["url"] + "/calculation/explain", follow_redirects=False).status_code

    with ThreadPoolExecutor(max_workers=6) as executor:
        responses = list(executor.map(request, range(6)))
    assert responses == [303] * 6
    assert [job["status"] for job in jobs(example)] == ["queued"]


def test_explicit_retry_invalidates_cache_atomically_but_reuses_pending_job(example, monkeypatch):
    monkeypatch.setattr('app.intelligence.explanation.generate_explanation', lambda *args: explanation())
    assert produce_explanation(example["database"], example["settings"], example["pid"], "alice")
    assert state(example)["price_explanation"]
    assert example["client"].post(example["url"] + "/calculation/explain", follow_redirects=False).status_code == 303
    assert state(example)["price_explanation"] is None
    assert len(jobs(example)) == 1
    # A result arriving while the job is still marked running must not be
    # deleted again by a concurrent retry that reuses the pending job.
    assert produce_explanation(example["database"], example["settings"], example["pid"], "alice")
    assert example["client"].post(example["url"] + "/calculation/explain", follow_redirects=False).status_code == 303
    assert state(example)["price_explanation"] == explanation()
    assert len(jobs(example)) == 1


def test_input_change_during_model_call_discards_outdated_response(example, monkeypatch):
    def explain(settings, calculation, config):
        assert str(calculation["sales_price"]) == "1749.60"
        # A separate database connection can write while the model is busy.
        set_quantity(example, "2")
        return explanation()

    monkeypatch.setattr('app.intelligence.explanation.generate_explanation', explain)
    assert produce_explanation(example["database"], example["settings"], example["pid"], "alice") is False
    with example["database"].connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM price_explanations WHERE process_id=?", (example["pid"],)).fetchone()[0] == 0
    assert state(example)["price_explanation"] is None
    assert str(quote_context(example)["calculation"]["sales_price"]) == "3139.20"
    assert queue_explanation(example["database"], example["pid"], "alice")
    monkeypatch.setattr('app.intelligence.explanation.generate_explanation', lambda *args: explanation("3139.20"))
    assert produce_explanation(example["database"], example["settings"], example["pid"], "alice")
    assert state(example)["price_explanation"] == explanation("3139.20")


def test_source_change_invalidates_cache_even_when_price_is_unchanged(example, monkeypatch):
    monkeypatch.setattr('app.intelligence.explanation.generate_explanation', lambda *args: explanation())
    assert produce_explanation(example["database"], example["settings"], example["pid"], "alice")
    old_fingerprint = quote_context(example)["calculation_fingerprint"]
    with example["database"].connect() as connection:
        connection.execute("UPDATE documents SET sha256='changed-customer-document' WHERE process_id=?", (example["pid"],))
    assert str(quote_context(example)["calculation"]["sales_price"]) == "1749.60"
    assert quote_context(example)["calculation_fingerprint"] != old_fingerprint
    assert state(example)["price_explanation"] is None
    assert queue_explanation(example["database"], example["pid"], "alice")


def test_incomplete_calculation_does_not_reuse_or_request_explanation(example, monkeypatch):
    monkeypatch.setattr('app.intelligence.explanation.generate_explanation', lambda *args: explanation())
    assert produce_explanation(example["database"], example["settings"], example["pid"], "alice")
    with example["database"].connect() as connection:
        config = json.loads(connection.execute("SELECT config FROM structured_quotes WHERE process_id=?", (example["pid"],)).fetchone()[0])
        config["calculation_date"] = "2027-01-01"
        connection.execute("UPDATE structured_quotes SET config=? WHERE process_id=?", (json.dumps(config), example["pid"]))

    def unexpected(*args, **kwargs):
        pytest.fail("Incomplete quotes must not reach the model")

    monkeypatch.setattr('app.intelligence.explanation.generate_explanation', unexpected)
    assert not quote_context(example)["calculation"]["complete"]
    assert state(example)["price_explanation"] is None
    assert not queue_explanation(example["database"], example["pid"], "alice")
    assert produce_explanation(example["database"], example["settings"], example["pid"], "alice")
    assert example["client"].post(example["url"] + "/calculation/explain", follow_redirects=False).status_code == 303
    assert jobs(example) == []


def test_full_processing_finishes_while_separate_explanation_worker_waits_for_model(tmp_path, monkeypatch):
    entered = threading.Event()
    release = threading.Event()
    calls = []

    def explain(settings, calculation, config):
        calls.append(str(calculation["sales_price"]))
        entered.set()
        assert release.wait(timeout=8), "The test must release the simulated model"
        return explanation(calls[-1])

    monkeypatch.setattr('app.intelligence.explanation.generate_explanation', explain)
    settings = Settings(tmp_path, tmp_path / "test.db", 2 * 1024 * 1024, "alice",
                        "http://unused", "", "unused", litellm_enabled=False)
    with TestClient(create_app(settings)) as client:
        try:
            upload_foundations(client)
            created = client.post("/processes", data={
                "customer": "Demo Gehäusetechnik GmbH", "project_name": "Spannvorrichtung",
                "offer_number": "EXPLAIN-WORKER", "requested_delivery": "2026-12-15",
            }, follow_redirects=False)
            url = created.headers["location"]
            pid = int(url.rsplit("/", 1)[-1])
            database = client.app.state.database
            with database.connect() as connection:
                connection.execute("UPDATE offer_processes SET created_at='2026-10-14T12:00:00+00:00' WHERE id=?", (pid,))
            for path in (ROOT / "Extern").iterdir():
                assert client.post(url + "/documents", files={"file": (path.name, path.read_bytes())},
                                   follow_redirects=False).status_code == 303
            assert client.post(url + "/auto-process", follow_redirects=False).status_code == 303
            assert entered.wait(timeout=6), "The worker did not request its separate explanation"
            with database.connect() as connection:
                process = connection.execute("SELECT status FROM offer_processes WHERE id=?", (pid,)).fetchone()
                full_job = connection.execute("SELECT status FROM jobs WHERE process_id=? AND job_type='full_process'", (pid,)).fetchone()
                explanation_job = connection.execute("SELECT status FROM jobs WHERE process_id=? AND job_type='price_explanation'", (pid,)).fetchone()
            assert process["status"] == "Entwurf erstellt"
            assert full_job["status"] == "completed"
            assert explanation_job["status"] == "running"
            response = client.get(url + "/status")
            assert response.json()["job"]["status"] == "completed"
            assert response.json()["price_explanation_pending"] is True
            assert client.get(url).status_code == 200
            assert calls == ["1749.60"]
        finally:
            release.set()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            with database.connect() as connection:
                row = connection.execute("SELECT payload FROM price_explanations WHERE process_id=?", (pid,)).fetchone()
                job = connection.execute("SELECT status FROM jobs WHERE process_id=? AND job_type='price_explanation'", (pid,)).fetchone()
            if row and job["status"] == "completed":
                assert json.loads(row["payload"]) == explanation()
                break
            time.sleep(.02)
        else:
            pytest.fail("The explanation job did not store its completed result")
        assert client.get(url + "/status").json()["price_explanation_pending"] is False
