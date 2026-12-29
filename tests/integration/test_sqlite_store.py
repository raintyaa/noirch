"""Integration tests against real SQLite WAL database files."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from noirch.domain.models import (
    ApprovalActionKind,
    ApprovalStatus,
    AuthorKind,
    TaskStatus,
)
from noirch.store.db import SCHEMA_VERSION, initialize_database, open_database
from noirch.store.repository import StateRepository

NOW = "2026-12-20T12:00:00+00:00"


def _open_repo(db_path: Path) -> tuple[sqlite3.Connection, StateRepository]:
    conn = open_database(db_path)
    initialize_database(conn)
    return conn, StateRepository(conn)


def test_pragmas_and_schema_version_are_enforced(tmp_path: Path) -> None:
    db_path = tmp_path / ".noirch" / "state.db"
    conn = open_database(db_path)
    try:
        initialize_database(conn)
        journal_mode = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
        fk_enabled = int(conn.execute("PRAGMA foreign_keys").fetchone()[0])
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        assert journal_mode == "wal"
        assert fk_enabled == 1
        assert version == SCHEMA_VERSION

        # Calling initialize_database again must be idempotent.
        initialize_database(conn)
        assert int(conn.execute("PRAGMA user_version").fetchone()[0]) == SCHEMA_VERSION
    finally:
        conn.close()


def test_refuse_newer_incompatible_schema_version(tmp_path: Path) -> None:
    db_path = tmp_path / ".noirch" / "state.db"
    conn = open_database(db_path)
    try:
        conn.execute("PRAGMA user_version = 99")
        with pytest.raises(RuntimeError, match="newer than supported"):
            initialize_database(conn)
    finally:
        conn.close()


def test_create_channel_with_root_task_and_idempotent_replay(tmp_path: Path) -> None:
    db_path = tmp_path / ".noirch" / "state.db"
    conn, repo = _open_repo(db_path)
    try:
        ch1, t1, m1 = repo.create_channel_with_root_task(
            channel_id="ch-1",
            workspace_name="demo",
            lead_agent_id="strategist",
            task_id="task-1",
            owner_agent_id="strategist",
            human_message_id="msg-1",
            human_content="Build launch checklist",
            command_id="cmd-root-1",
            isolation_path="outputs/task-1",
            now=NOW,
        )
        # Replaying the same command_id must return existing records without duplicating.
        ch2, t2, m2 = repo.create_channel_with_root_task(
            channel_id="ch-dup",
            workspace_name="demo",
            lead_agent_id="strategist",
            task_id="task-dup",
            owner_agent_id="strategist",
            human_message_id="msg-dup",
            human_content="Build launch checklist",
            command_id="cmd-root-1",
            isolation_path="outputs/task-dup",
            now=NOW,
        )
        assert ch1.id == ch2.id == "ch-1"
        assert t1.id == t2.id == "task-1"
        assert m1.id == m2.id == "msg-1"
        assert len(repo.list_tasks("ch-1")) == 1
        assert len(repo.list_messages("ch-1")) == 1
        events = repo.list_events("ch-1")
        assert len(events) == 1
        assert events[0].type == "task_created"
    finally:
        conn.close()


def test_atomic_task_claim_across_two_connections(tmp_path: Path) -> None:
    db_path = tmp_path / ".noirch" / "state.db"
    conn1, repo1 = _open_repo(db_path)
    conn2 = open_database(db_path)
    repo2 = StateRepository(conn2)
    try:
        repo1.create_channel_with_root_task(
            channel_id="ch-1",
            workspace_name="demo",
            lead_agent_id="strategist",
            task_id="task-1",
            owner_agent_id="strategist",
            human_message_id="msg-1",
            human_content="Coordinate plan",
            command_id="cmd-1",
            isolation_path=None,
            now=NOW,
        )
        first = repo1.claim_task("task-1", now=NOW)
        second = repo2.claim_task("task-1", now=NOW)
        assert first is True
        assert second is False
        task = repo2.get_task("task-1")
        assert task is not None and task.status is TaskStatus.RUNNING

        # No remaining queued tasks to claim.
        assert repo1.claim_next_queued_task("ch-1", now=NOW) is None
    finally:
        conn2.close()
        conn1.close()


def test_message_command_id_idempotency(tmp_path: Path) -> None:
    db_path = tmp_path / ".noirch" / "state.db"
    conn, repo = _open_repo(db_path)
    try:
        repo.create_channel_with_root_task(
            channel_id="ch-1",
            workspace_name="demo",
            lead_agent_id="strategist",
            task_id="task-1",
            owner_agent_id="strategist",
            human_message_id="msg-0",
            human_content="Start",
            command_id="cmd-0",
            isolation_path=None,
            now=NOW,
        )
        msg1, created1 = repo.append_message(
            message_id="msg-turn-1",
            channel_id="ch-1",
            task_id="task-1",
            author_kind=AuthorKind.AGENT,
            author_id="strategist",
            content="Draft v1",
            command_id="task-1:turn:1",
            now=NOW,
        )
        msg2, created2 = repo.append_message(
            message_id="msg-turn-1-dup",
            channel_id="ch-1",
            task_id="task-1",
            author_kind=AuthorKind.AGENT,
            author_id="strategist",
            content="Draft v1 duplicate",
            command_id="task-1:turn:1",
            now=NOW,
        )
        assert created1 is True
        assert created2 is False
        assert msg2.id == msg1.id
        assert len(repo.list_messages("ch-1")) == 2
        posted_events = [e for e in repo.list_events("ch-1") if e.type == "message_posted"]
        assert len(posted_events) == 1
    finally:
        conn.close()


def test_subtask_approval_cancel_tree_and_event_replay(tmp_path: Path) -> None:
    db_path = tmp_path / ".noirch" / "state.db"
    conn, repo = _open_repo(db_path)
    try:
        repo.create_channel_with_root_task(
            channel_id="ch-1",
            workspace_name="demo",
            lead_agent_id="strategist",
            task_id="root",
            owner_agent_id="strategist",
            human_message_id="msg-0",
            human_content="Draft spec",
            command_id="cmd-0",
            isolation_path=None,
            now=NOW,
        )
        sub = repo.create_subtask(
            subtask_id="sub-1",
            parent_task_id="root",
            channel_id="ch-1",
            owner_agent_id="critic",
            hop_count=1,
            now=NOW,
        )
        parent = repo.get_task("root")
        assert parent is not None and parent.status is TaskStatus.WAITING_SUBTASK
        assert sub.status is TaskStatus.QUEUED and sub.hop_count == 1

        approval = repo.create_approval(
            approval_id="apr-1",
            task_id="sub-1",
            agent_id="critic",
            action_kind=ApprovalActionKind.HANDOFF,
            summary="Confirm handoff",
            payload={"target": "strategist"},
            now=NOW,
        )
        assert approval.status is ApprovalStatus.PENDING
        assert len(repo.list_pending_approvals("ch-1")) == 1

        # Reject double-resolve after resolving once.
        repo.resolve_approval(
            "apr-1",
            status=ApprovalStatus.APPROVED,
            feedback=None,
            next_task_status=TaskStatus.QUEUED,
            now=NOW,
        )
        with pytest.raises(ValueError, match="already resolved"):
            repo.resolve_approval(
                "apr-1",
                status=ApprovalStatus.REJECTED,
                feedback="too late",
                next_task_status=TaskStatus.PAUSED,
                now=NOW,
            )

        # Create a second pending approval on root, then cancel the entire tree.
        repo.create_approval(
            approval_id="apr-2",
            task_id="root",
            agent_id="strategist",
            action_kind=ApprovalActionKind.FINALIZE,
            summary="Finalize draft",
            payload={"artifacts": []},
            now=NOW,
        )
        cancelled = repo.cancel_task_tree("root", now=NOW)
        assert set(cancelled) == {"root", "sub-1"}
        apr2 = repo.get_approval("apr-2")
        assert apr2 is not None and apr2.status is ApprovalStatus.CANCELLED
        assert repo.list_pending_approvals("ch-1") == []

        all_events = repo.list_events("ch-1")
        assert len(all_events) >= 6
        assert [e.seq for e in all_events] == sorted(e.seq for e in all_events)
        tail = repo.list_events("ch-1", after_seq=all_events[2].seq)
        assert [e.seq for e in tail] == [e.seq for e in all_events[3:]]
    finally:
        conn.close()
