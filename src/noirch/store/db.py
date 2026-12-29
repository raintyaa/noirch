"""SQLite WAL connection management, transactions, and schema migrations."""

from __future__ import annotations

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 2

_SCHEMA_V1_SQL = """
CREATE TABLE channels (
    id TEXT PRIMARY KEY,
    workspace_name TEXT NOT NULL,
    lead_agent_id TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE tasks (
    id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    parent_task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
    owner_agent_id TEXT NOT NULL,
    status TEXT NOT NULL,
    turn_count INTEGER NOT NULL DEFAULT 0,
    hop_count INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    isolation_path TEXT,
    model_override TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX idx_tasks_channel_status ON tasks(channel_id, status, created_at);
CREATE INDEX idx_tasks_parent ON tasks(parent_task_id);

CREATE TABLE messages (
    id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    author_kind TEXT NOT NULL,
    author_id TEXT NOT NULL,
    reply_to_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
    content TEXT NOT NULL,
    command_id TEXT UNIQUE,
    created_at TEXT NOT NULL
);

CREATE INDEX idx_messages_channel_created ON messages(channel_id, created_at);

CREATE TABLE approvals (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    agent_id TEXT NOT NULL,
    action_kind TEXT NOT NULL,
    summary TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL,
    feedback TEXT,
    created_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE INDEX idx_approvals_status ON approvals(status, created_at);
CREATE INDEX idx_approvals_task ON approvals(task_id);

CREATE TABLE events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX idx_events_channel_seq ON events(channel_id, seq);
"""


def open_database(db_path: Path | str) -> sqlite3.Connection:
    """Open a SQLite connection configured with mandatory Noirch WAL PRAGMAs."""
    path_str = str(db_path)
    if path_str != ":memory:":
        Path(path_str).parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(path_str, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA temp_store = MEMORY;")
    return conn


@contextmanager
def immediate_transaction(conn: sqlite3.Connection) -> Generator[sqlite3.Cursor]:
    """Run a write transaction with `BEGIN IMMEDIATE`, committing or rolling back."""
    cursor = conn.cursor()
    cursor.execute("BEGIN IMMEDIATE")
    try:
        yield cursor
    except BaseException:
        cursor.execute("ROLLBACK")
        cursor.close()
        raise
    else:
        cursor.execute("COMMIT")
        cursor.close()


def initialize_database(conn: sqlite3.Connection) -> None:
    """Apply forward-only SQLite schema migrations up to `SCHEMA_VERSION`."""
    row = conn.execute("PRAGMA user_version").fetchone()
    current_version = int(row[0]) if row is not None else 0

    if current_version > SCHEMA_VERSION:
        raise RuntimeError(
            f"Database schema version {current_version} is newer than supported "
            f"version {SCHEMA_VERSION}."
        )

    if current_version == 0:
        with immediate_transaction(conn) as cursor:
            for statement in _split_sql_statements(_SCHEMA_V1_SQL):
                cursor.execute(statement)
            cursor.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    elif current_version == 1:
        with immediate_transaction(conn) as cursor:
            cursor.execute("ALTER TABLE tasks ADD COLUMN model_override TEXT")
            cursor.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def _split_sql_statements(script: str) -> list[str]:
    return [stmt.strip() for stmt in script.split(";") if stmt.strip()]
