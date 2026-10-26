"""Cache grounded price explanations; model calls run in the job worker."""
from __future__ import annotations

import json

from fastapi import Depends
from fastapi.responses import RedirectResponse

from ..db import now


SCHEMA = """
CREATE TABLE IF NOT EXISTS price_explanations (
 process_id INTEGER PRIMARY KEY REFERENCES offer_processes(id) ON DELETE CASCADE,
 fingerprint TEXT NOT NULL,
 payload TEXT NOT NULL
);
"""


def explanation_state(connection, process_id, context):
    quote = context['calculation']
    row = connection.execute('SELECT * FROM price_explanations WHERE process_id=?', (process_id,)).fetchone()
    explanation = None
    if quote.get('complete') and row and row['fingerprint'] == context['calculation_fingerprint']:
        explanation = json.loads(row['payload'])
    pending = bool(connection.execute("SELECT 1 FROM jobs WHERE process_id=? AND job_type='price_explanation' AND status IN ('queued','running')", (process_id,)).fetchone())
    return {'price_explanation': explanation, 'price_explanation_pending': pending}


def queue_explanation(database, process_id, owner, *, force=False):
    from ..calculation.selection import calculation_context
    with database.connect() as connection:
        connection.execute('BEGIN IMMEDIATE')
        process = connection.execute('SELECT currency FROM offer_processes WHERE id=? AND owner=?', (process_id, owner)).fetchone()
        if not process:
            return False
        context = calculation_context(connection, process_id, owner, process['currency'])
        if not context.get('structured_active') or not context['calculation']['complete']:
            return False
        state = explanation_state(connection, process_id, context)
        if state['price_explanation_pending'] or (state['price_explanation'] and not force):
            return False
        if force:
            connection.execute('DELETE FROM price_explanations WHERE process_id=?', (process_id,))
        stamp = now()
        connection.execute("INSERT INTO jobs(process_id,job_type,status,created_at,updated_at) VALUES(?,'price_explanation','queued',?,?)", (process_id, stamp, stamp))
        return True


def produce_explanation(database, settings, process_id, owner):
    from ..calculation.selection import calculation_context
    from .explanation import generate_explanation
    with database.connect() as connection:
        process = connection.execute('SELECT currency FROM offer_processes WHERE id=? AND owner=?', (process_id, owner)).fetchone()
        if not process:
            return True
        context = calculation_context(connection, process_id, owner, process['currency'])
        if not context.get('structured_active') or not context['calculation']['complete']:
            return True
        fingerprint = context['calculation_fingerprint']
        cached = explanation_state(connection, process_id, context)['price_explanation']
        if cached:
            return True
    # No database transaction is kept open while waiting for the model.
    result = generate_explanation(settings, context['calculation'], context['structured_config'])
    with database.connect() as connection:
        process = connection.execute('SELECT currency FROM offer_processes WHERE id=? AND owner=?', (process_id, owner)).fetchone()
        if not process:
            return True
        current = calculation_context(connection, process_id, owner, process['currency'])
        if current['calculation_fingerprint'] != fingerprint:
            return False  # Changed inputs: discard this response and queue a fresh one.
        connection.execute('INSERT INTO price_explanations(process_id,fingerprint,payload) VALUES(?,?,?) '
                           'ON CONFLICT(process_id) DO UPDATE SET fingerprint=excluded.fingerprint,payload=excluded.payload',
                           (process_id, fingerprint, json.dumps(result, ensure_ascii=False)))
    return True


def register_routes(app, database, user, get_process):
    @app.post('/processes/{process_id}/calculation/explain')
    def explain(process_id: int, owner: str = Depends(user)):
        with database.connect() as connection:
            get_process(connection, process_id, owner)
        # Cache invalidation and queuing are atomic; an in-flight request is reused.
        queue_explanation(database, process_id, owner, force=True)
        return RedirectResponse(f'/processes/{process_id}#calculation', status_code=303)
