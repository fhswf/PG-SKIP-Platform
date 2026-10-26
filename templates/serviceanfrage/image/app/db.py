from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Iterator


MASTER_FIELDS = ("sap_item_code", "supplier_code", "warehouse_code", "purchase_price", "currency", "purchase_unit", "sales_price", "sales_unit")


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS service_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  owner TEXT NOT NULL,
  customer_name TEXT NOT NULL,
  customer_email TEXT NOT NULL,
  subject TEXT NOT NULL,
  request_text TEXT NOT NULL,
  category TEXT,
  priority TEXT,
  spare_part_ref TEXT,
  inventory_status TEXT,
  inventory_detail TEXT,
  response_text TEXT,
  analysis_mode TEXT,
  analysis_warning TEXT,
  analysis_summary TEXT NOT NULL DEFAULT '',
  internal_note TEXT NOT NULL DEFAULT '',
  recommended_action TEXT NOT NULL DEFAULT '',
  selected_action TEXT NOT NULL DEFAULT '',
  processing_method TEXT NOT NULL DEFAULT '',
  inquiry_text TEXT NOT NULL DEFAULT '',
  material_items TEXT NOT NULL DEFAULT '[]',
  erp_orders TEXT NOT NULL DEFAULT '{}',
  inquiry_needed INTEGER,
  inquiry_reason TEXT NOT NULL DEFAULT '',
  direct_solution INTEGER NOT NULL DEFAULT 1,
  resolved_at TEXT,
  resolution_sent_at TEXT,
  status TEXT NOT NULL DEFAULT 'Erfasst',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS knowledge_documents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  owner TEXT NOT NULL,
  original_name TEXT NOT NULL,
  stored_name TEXT NOT NULL,
  media_type TEXT,
  sha256 TEXT NOT NULL,
  extracted_text TEXT NOT NULL,
  extraction_status TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS inventory_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  owner TEXT NOT NULL,
  sku TEXT NOT NULL,
  description TEXT NOT NULL,
  stock REAL NOT NULL DEFAULT 0,
  unit TEXT NOT NULL DEFAULT 'Stk.',
  sap_item_code TEXT NOT NULL DEFAULT '',
  supplier_code TEXT NOT NULL DEFAULT '',
  warehouse_code TEXT NOT NULL DEFAULT '',
  purchase_price TEXT NOT NULL DEFAULT '',
  currency TEXT NOT NULL DEFAULT '',
  purchase_unit TEXT NOT NULL DEFAULT '',
  sales_price TEXT NOT NULL DEFAULT '',
  sales_unit TEXT NOT NULL DEFAULT '',
  source_name TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(owner, sku)
);
CREATE TABLE IF NOT EXISTS rag_matches (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  service_request_id INTEGER NOT NULL REFERENCES service_requests(id) ON DELETE CASCADE,
  knowledge_document_id INTEGER NOT NULL REFERENCES knowledge_documents(id) ON DELETE CASCADE,
  score REAL NOT NULL,
  excerpt TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS service_actions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  service_request_id INTEGER NOT NULL REFERENCES service_requests(id) ON DELETE CASCADE,
  action_type TEXT NOT NULL,
  status TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  service_request_id INTEGER NOT NULL REFERENCES service_requests(id) ON DELETE CASCADE,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  details TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_service_owner ON service_requests(owner);
CREATE INDEX IF NOT EXISTS idx_knowledge_owner ON knowledge_documents(owner);
CREATE INDEX IF NOT EXISTS idx_inventory_owner_sku ON inventory_items(owner, sku);
CREATE INDEX IF NOT EXISTS idx_rag_request ON rag_matches(service_request_id);
CREATE INDEX IF NOT EXISTS idx_actions_request ON service_actions(service_request_id);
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
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(service_requests)")}
            if "resolved_at" not in columns:
                connection.execute("ALTER TABLE service_requests ADD COLUMN resolved_at TEXT")
            if "resolution_sent_at" not in columns:
                connection.execute("ALTER TABLE service_requests ADD COLUMN resolution_sent_at TEXT")
            if "analysis_summary" not in columns:
                connection.execute("ALTER TABLE service_requests ADD COLUMN analysis_summary TEXT NOT NULL DEFAULT ''")
            if "internal_note" not in columns:
                connection.execute("ALTER TABLE service_requests ADD COLUMN internal_note TEXT NOT NULL DEFAULT ''")
            for column in ("recommended_action", "selected_action", "inquiry_reason", "processing_method", "inquiry_text"):
                if column not in columns:
                    connection.execute(f"ALTER TABLE service_requests ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
            if "inquiry_needed" not in columns:
                connection.execute("ALTER TABLE service_requests ADD COLUMN inquiry_needed INTEGER")
            for column, default in (("material_items", "[]"), ("erp_orders", "{}")):
                if column not in columns:
                    connection.execute(f"ALTER TABLE service_requests ADD COLUMN {column} TEXT NOT NULL DEFAULT '{default}'")
            inventory_columns = {row["name"] for row in connection.execute("PRAGMA table_info(inventory_items)")}
            for column in MASTER_FIELDS:
                if column not in inventory_columns:
                    connection.execute(f"ALTER TABLE inventory_items ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")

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

    def audit(self, connection: sqlite3.Connection, request_id: int, actor: str, action: str, details: str = "") -> None:
        connection.execute(
            "INSERT INTO audit_events(service_request_id, actor, action, details, created_at) VALUES (?, ?, ?, ?, ?)",
            (request_id, actor, action, details, now()),
        )
