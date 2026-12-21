"""Integration tests for startup crash recovery across SQLite reopen."""

from __future__ import annotations

from pathlib import Path

from noirch.domain.models import (
    ApprovalActionKind,
    ApprovalStatus,
    TaskStatus,
)
from noirch.runtime.recovery import reconcile_on_startup
from noirch.store.db import initialize_database, open_database
from noirch.store.repository import StateRepository

NOW_BEFORE = "2026-12-21T04:00:00+00:00"
NOW_RECOVER = "2026-12-21T04:55:00+00:00"


def test_reconcile_on_startup_recovers_interrupted_and_orphan_state(tmp_path: Path) -> None:
    db_path = tmp_path / ".noirch" / "state.db"

    # Simulate a process that crashed mid-run without clean shutdown.
    conn1 = open_database(db_path)
    initialize_database(conn1)
    repo1 = StateRepository(conn1)

    # Task A: left in `running`.
    repo1.create_channel_with_root_task(
        channel_id="ch-a",
        workspace_name="demo",
        lead_agent_id="strategist",
        task_id="task-a",
        owner_agent_id="strategist",
        human_message_id="msg-a",
        human_content="Interrupted task",
        command_id="cmd-a",
        isolation_path=None,
        now=NOW_BEFORE,
    )
    assert repo1.claim_task("task-a", now=NOW_BEFORE) is True

    # Task B: waiting for human approval (must stay pending to be re-prompted).
    repo1.create_channel_with_root_task(
        channel_id="ch-b",
        workspace_name="demo",
        lead_agent_id="strategist",
        task_id="task-b",
        owner_agent_id="strategist",
        human_message_id="msg-b",
        human_content="Needs approval",
        command_id="cmd-b",
        isolation_path=None,
        now=NOW_BEFORE,
    )
    apr_live = repo1.create_approval(
        approval_id="apr-live",
        task_id="task-b",
        agent_id="strategist",
        action_kind=ApprovalActionKind.FINALIZE,
        summary="Ready to approve",
        payload={"artifacts": []},
        now=NOW_BEFORE,
    )

    # Task C: failed while an approval remained pending (orphan approval must be closed).
    repo1.create_channel_with_root_task(
        channel_id="ch-c",
        workspace_name="demo",
        lead_agent_id="strategist",
        task_id="task-c",
        owner_agent_id="strategist",
        human_message_id="msg-c",
        human_content="Failed task with orphan approval",
        command_id="cmd-c",
        isolation_path=None,
        now=NOW_BEFORE,
    )
    apr_orphan = repo1.create_approval(
        approval_id="apr-orphan",
        task_id="task-c",
        agent_id="strategist",
        action_kind=ApprovalActionKind.HANDOFF,
        summary="Stale handoff",
        payload={"target": "critic"},
        now=NOW_BEFORE,
    )
    repo1.update_task_state(
        "task-c",
        status=TaskStatus.FAILED,
        last_error="boom",
        now=NOW_BEFORE,
    )
    conn1.close()

    # Reopen fresh connection and run startup crash recovery.
    conn2 = open_database(db_path)
    try:
        initialize_database(conn2)
        repo2 = StateRepository(conn2)

        report1 = reconcile_on_startup(repo2, now=NOW_RECOVER)
        assert report1.paused_task_ids == ("task-a",)
        assert report1.pending_approval_ids == (apr_live.id,)
        assert report1.closed_orphan_approval_ids == (apr_orphan.id,)

        task_a = repo2.get_task("task-a")
        assert task_a is not None
        assert task_a.status is TaskStatus.PAUSED
        assert task_a.last_error == "interrupted"

        interrupted_events = [e for e in repo2.list_events("ch-a") if e.type == "task_interrupted"]
        assert len(interrupted_events) == 1

        live_row = repo2.get_approval(apr_live.id)
        assert live_row is not None and live_row.status is ApprovalStatus.PENDING

        orphan_row = repo2.get_approval(apr_orphan.id)
        assert orphan_row is not None and orphan_row.status is ApprovalStatus.CANCELLED
        assert orphan_row.resolved_at == NOW_RECOVER

        # Second pass must be completely idempotent (no duplicate events).
        report2 = reconcile_on_startup(repo2, now=NOW_RECOVER)
        assert report2.paused_task_ids == ()
        assert report2.pending_approval_ids == (apr_live.id,)
        assert report2.closed_orphan_approval_ids == ()

        assert len([e for e in repo2.list_events("ch-a") if e.type == "task_interrupted"]) == 1
        assert (
            len([e for e in repo2.list_events("ch-c") if e.type == "approval_orphan_closed"]) == 1
        )
    finally:
        conn2.close()
