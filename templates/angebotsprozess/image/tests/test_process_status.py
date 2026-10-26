"""Polling must not combine process and job states from different commits."""
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import now
from app.main import create_app
from app.web.context import AppContext


def test_status_reads_process_jobs_and_explanation_from_one_snapshot(tmp_path, monkeypatch):
    original_get_process = AppContext.get_process
    published = False

    def publish_after_process_read(connection, process_id, owner):
        nonlocal published
        process = original_get_process(connection, process_id, owner)
        if not published:
            # A different connection commits the worker result after the first
            # SELECT. WAL permits the commit while the polling reader is open.
            with app.state.database.connect() as worker:
                worker.execute("UPDATE offer_processes SET status='Entwurf erstellt' WHERE id=?", (process_id,))
                worker.execute("UPDATE jobs SET status='completed' WHERE process_id=?", (process_id,))
            published = True
        return process

    monkeypatch.setattr(AppContext, 'get_process', staticmethod(publish_after_process_read))
    settings = Settings(tmp_path, tmp_path / 'test.db', 1024, 'alice',
                        'http://unused', '', 'unused', litellm_enabled=False)
    app = create_app(settings)
    # Initialize without lifespan so this test controls worker commits exactly.
    app.state.database.initialize()
    with app.state.database.connect() as connection:
        assert connection.execute('PRAGMA journal_mode=WAL').fetchone()[0] == 'wal'
        process_id = connection.execute(
            "INSERT INTO offer_processes(owner,customer,project_name,offer_number,status,created_at,updated_at) "
            "VALUES('alice','Kunde','Projekt','STATUS','Automatische Verarbeitung läuft',?,?)",
            (now(), now()),
        ).lastrowid
        for job_type in ('full_process', 'price_explanation'):
            connection.execute(
                "INSERT INTO jobs(process_id,job_type,status,created_at,updated_at) VALUES(?,?,'running',?,?)",
                (process_id, job_type, now(), now()),
            )

    client = TestClient(app)
    url = f'/processes/{process_id}/status'
    assert client.get(url, headers={'X-User': 'bob'}).status_code == 404
    assert not published

    state = client.get(url).json()
    assert published
    assert state == {
        'status': 'Automatische Verarbeitung läuft',
        'job': {'status': 'running', 'error': None, 'result_mode': None, 'warning': None},
        'price_explanation_pending': True,
    }
    assert client.get(url).json() == {
        'status': 'Entwurf erstellt',
        'job': {'status': 'completed', 'error': None, 'result_mode': None, 'warning': None},
        'price_explanation_pending': False,
    }
