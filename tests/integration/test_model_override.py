"""Integration tests for SQLite schema v2 migration and per-task model_override."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from noirch.adapters.fake import FakeWorkerAdapter
from noirch.runtime.loop import ApprovalDecision, OrchestrationLoop
from noirch.store.db import SCHEMA_VERSION, initialize_database, open_database
from noirch.store.repository import StateRepository
from noirch.workspace import init_workspace


def test_sqlite_v1_migrates_to_v2_preserving_existing_rows(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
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
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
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
        CREATE TABLE events (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id TEXT NOT NULL UNIQUE,
            channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
            task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
            type TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        INSERT INTO channels VALUES (
            'ch-old', 'demo', 'architect', 'active', '2026-01-01T00:00:00Z'
        );
        INSERT INTO tasks VALUES (
            'task-old', 'ch-old', NULL, 'architect', 'completed',
            1, 0, 0, NULL, NULL, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z'
        );
        PRAGMA user_version = 1;
        """
    )
    conn.commit()
    conn.close()

    migrated = open_database(db_path)
    try:
        initialize_database(migrated)
        version_row = migrated.execute("PRAGMA user_version").fetchone()
        assert version_row is not None
        assert int(version_row[0]) == SCHEMA_VERSION

        repo = StateRepository(migrated)
        task = repo.get_task("task-old")
        assert task is not None
        assert task.owner_agent_id == "architect"
        assert task.model_override is None
    finally:
        migrated.close()


@pytest.mark.asyncio
async def test_model_override_applies_only_to_target_task(tmp_path: Path) -> None:
    ws = init_workspace(tmp_path / "proj", name="Override Test", template="coding")
    conn = open_database(ws.db_path())
    try:
        initialize_database(conn)
        repo = StateRepository(conn)
        final_json = json.dumps(
            {
                "reply": "All done.",
                "action": "final",
                "target": None,
                "artifacts": [],
            }
        )
        adapter = FakeWorkerAdapter(responses=[final_json, final_json])
        loop = OrchestrationLoop(
            workspace=ws,
            repo=repo,
            adapter=adapter,
            approval_handler=lambda _a, _t: ApprovalDecision(choice="approve"),
        )

        override_outcome = await loop.start_request(
            "Use override model for this task.",
            model_override="cx/gpt-6-luna",
        )
        default_outcome = await loop.start_request("Use default agent model.")

        assert override_outcome.status.value == "completed"
        assert default_outcome.status.value == "completed"
        assert [p.model for p in adapter.recorded_packets] == [
            "cx/gpt-6-luna",
            ws.agent_map()["architect"].model,
        ]
        override_task = repo.get_task(override_outcome.root_task_id)
        default_task = repo.get_task(default_outcome.root_task_id)
        assert override_task is not None and override_task.model_override == "cx/gpt-6-luna"
        assert default_task is not None and default_task.model_override is None
    finally:
        conn.close()
