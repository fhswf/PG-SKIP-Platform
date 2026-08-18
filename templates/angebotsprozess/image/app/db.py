from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Iterator


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS offer_processes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  owner TEXT NOT NULL,
  customer TEXT NOT NULL,
  project_name TEXT NOT NULL,
  offer_number TEXT NOT NULL,
  offer_deadline TEXT,
  requested_delivery TEXT,
  language TEXT NOT NULL DEFAULT 'de',
  currency TEXT NOT NULL DEFAULT 'EUR',
  selected_template_id INTEGER,
  status TEXT NOT NULL DEFAULT 'Angelegt',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  process_id INTEGER NOT NULL REFERENCES offer_processes(id) ON DELETE CASCADE,
  original_name TEXT NOT NULL,
  stored_name TEXT NOT NULL,
  media_type TEXT,
  sha256 TEXT NOT NULL,
  extraction_status TEXT NOT NULL DEFAULT 'hochgeladen',
  extracted_text TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS requirements (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  process_id INTEGER NOT NULL REFERENCES offer_processes(id) ON DELETE CASCADE,
  document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL,
  category TEXT NOT NULL,
  requirement_text TEXT NOT NULL,
  source_locator TEXT NOT NULL,
  confidence REAL NOT NULL DEFAULT 0.5,
  kind TEXT NOT NULL DEFAULT 'Anforderung',
  approved INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_templates (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  owner TEXT NOT NULL,
  name TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  stored_name TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS internal_documents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  owner TEXT NOT NULL,
  original_name TEXT NOT NULL,
  stored_name TEXT NOT NULL,
  media_type TEXT,
  document_type TEXT NOT NULL DEFAULT 'Referenzdokument',
  sha256 TEXT NOT NULL,
  extraction_status TEXT NOT NULL DEFAULT 'hochgeladen',
  extracted_text TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS price_entries (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  internal_document_id INTEGER NOT NULL REFERENCES internal_documents(id) ON DELETE CASCADE,
  sku TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL,
  unit_price REAL NOT NULL,
  currency TEXT NOT NULL DEFAULT 'EUR',
  unit TEXT NOT NULL DEFAULT 'Stk.',
  source_locator TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS generated_artifacts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  process_id INTEGER NOT NULL REFERENCES offer_processes(id) ON DELETE CASCADE,
  artifact_type TEXT NOT NULL,
  filename TEXT NOT NULL,
  stored_name TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS draft_sections (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  process_id INTEGER NOT NULL REFERENCES offer_processes(id) ON DELETE CASCADE,
  section_type TEXT NOT NULL,
  title TEXT NOT NULL,
  content TEXT NOT NULL,
  sort_order INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL,
  UNIQUE(process_id, section_type)
);
CREATE TABLE IF NOT EXISTS bom_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  process_id INTEGER NOT NULL REFERENCES offer_processes(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  category TEXT NOT NULL,
  description TEXT NOT NULL,
  quantity REAL NOT NULL DEFAULT 1,
  unit TEXT NOT NULL DEFAULT 'Stk.',
  source_locator TEXT NOT NULL DEFAULT '',
  unit_price REAL,
  price_currency TEXT,
  price_source TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS email_drafts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  process_id INTEGER NOT NULL UNIQUE REFERENCES offer_processes(id) ON DELETE CASCADE,
  recipient TEXT NOT NULL,
  subject TEXT NOT NULL,
  body TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'Entwurf',
  sent_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS email_attachments (
  email_draft_id INTEGER NOT NULL REFERENCES email_drafts(id) ON DELETE CASCADE,
  artifact_id INTEGER NOT NULL REFERENCES generated_artifacts(id) ON DELETE CASCADE,
  PRIMARY KEY(email_draft_id, artifact_id)
);
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  process_id INTEGER NOT NULL REFERENCES offer_processes(id) ON DELETE CASCADE,
  job_type TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',
  error TEXT,
  result_mode TEXT,
  warning TEXT,
  template_id INTEGER REFERENCES document_templates(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  process_id INTEGER NOT NULL REFERENCES offer_processes(id) ON DELETE CASCADE,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  details TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_process_owner ON offer_processes(owner);
CREATE INDEX IF NOT EXISTS idx_documents_process ON documents(process_id);
CREATE INDEX IF NOT EXISTS idx_requirements_process ON requirements(process_id);
CREATE INDEX IF NOT EXISTS idx_sections_process ON draft_sections(process_id);
CREATE INDEX IF NOT EXISTS idx_bom_process ON bom_items(process_id);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_internal_documents_owner ON internal_documents(owner);
CREATE INDEX IF NOT EXISTS idx_price_entries_document ON price_entries(internal_document_id);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path):
        self.path = path

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.executescript(SCHEMA)
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(offer_processes)")}
            if "selected_template_id" not in columns:
                connection.execute("ALTER TABLE offer_processes ADD COLUMN selected_template_id INTEGER")
            job_columns = {row["name"] for row in connection.execute("PRAGMA table_info(jobs)")}
            if "result_mode" not in job_columns:
                connection.execute("ALTER TABLE jobs ADD COLUMN result_mode TEXT")
            if "warning" not in job_columns:
                connection.execute("ALTER TABLE jobs ADD COLUMN warning TEXT")
            if "template_id" not in job_columns:
                connection.execute("ALTER TABLE jobs ADD COLUMN template_id INTEGER REFERENCES document_templates(id) ON DELETE SET NULL")
            template_columns = {row["name"] for row in connection.execute("PRAGMA table_info(document_templates)")}
            if "description" not in template_columns:
                connection.execute("ALTER TABLE document_templates ADD COLUMN description TEXT NOT NULL DEFAULT ''")
            if "updated_at" not in template_columns:
                connection.execute("ALTER TABLE document_templates ADD COLUMN updated_at TEXT")
                connection.execute("UPDATE document_templates SET updated_at=created_at WHERE updated_at IS NULL")
            bom_columns = {row["name"] for row in connection.execute("PRAGMA table_info(bom_items)")}
            if "unit_price" not in bom_columns:
                connection.execute("ALTER TABLE bom_items ADD COLUMN unit_price REAL")
            if "price_currency" not in bom_columns:
                connection.execute("ALTER TABLE bom_items ADD COLUMN price_currency TEXT")
            if "price_source" not in bom_columns:
                connection.execute("ALTER TABLE bom_items ADD COLUMN price_source TEXT NOT NULL DEFAULT ''")
            connection.execute("UPDATE jobs SET status='queued', error=NULL WHERE status='running'")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def audit(self, connection: sqlite3.Connection, process_id: int, actor: str, action: str, details: str = "") -> None:
        connection.execute(
            "INSERT INTO audit_events(process_id, actor, action, details, created_at) VALUES (?, ?, ?, ?, ?)",
            (process_id, actor, action, details, now()),
        )
