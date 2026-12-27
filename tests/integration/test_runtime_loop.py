"""Integration tests for OrchestrationLoop with FakeWorkerAdapter and real SQLite WAL."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import pytest

from noirch.adapters.base import AdapterErrorKind, TurnError, TurnResult
from noirch.adapters.fake import FakeWorkerAdapter
from noirch.domain.models import (
    AgentSpec,
    Approval,
    ApprovalActionKind,
    Task,
    TaskStatus,
    WorkspaceLimits,
)
from noirch.runtime.loop import ApprovalDecision, OrchestrationLoop
from noirch.store.db import initialize_database, open_database
from noirch.store.repository import StateRepository
from noirch.workspace.loader import WorkspaceConfig


def _workspace(
    tmp_path: Path,
    *,
    approval_on: frozenset[str] = frozenset({"finalize"}),
    limits: WorkspaceLimits | None = None,
) -> WorkspaceConfig:
    root = tmp_path / "ws"
    root.mkdir(parents=True, exist_ok=True)
    return WorkspaceConfig(
        root_dir=root.resolve(),
        name="loop-demo",
        lead_agent_id="strategist",
        approval_on=approval_on,
        limits=limits if limits is not None else WorkspaceLimits(),
        agents=(
            AgentSpec(
                id="strategist",
                name="Strategist",
                role="Plans deliverables",
                model="mock-a",
                system_prompt="Plan clearly.",
            ),
            AgentSpec(
                id="critic",
                name="Critic",
                role="Reviews drafts",
                model="mock-b",
                system_prompt="Critique constructively.",
            ),
        ),
    )


def _open_repo(ws: WorkspaceConfig) -> tuple[sqlite3.Connection, StateRepository]:
    conn = open_database(ws.db_path())
    initialize_database(conn)
    return conn, StateRepository(conn)


@pytest.mark.asyncio
async def test_two_agent_assign_reply_finalize_approve(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    conn, repo = _open_repo(ws)
    try:
        adapter = FakeWorkerAdapter(
            by_agent={
                "strategist": [
                    json.dumps(
                        {
                            "reply": "Please review my draft.",
                            "action": "assign",
                            "target": "critic",
                        }
                    ),
                    json.dumps(
                        {
                            "reply": "Final plan ready.",
                            "action": "final",
                            "artifacts": [{"name": "plan.md", "content": "# Plan\nv1\n"}],
                        }
                    ),
                ],
                "critic": [
                    json.dumps(
                        {
                            "reply": "Looks good, ship it.",
                            "action": "reply",
                        }
                    )
                ],
            }
        )
        seen_approvals: list[ApprovalActionKind] = []

        def approve_all(approval: Approval, _task: Task) -> ApprovalDecision:
            seen_approvals.append(approval.action_kind)
            return ApprovalDecision(choice="approve")

        loop = OrchestrationLoop(
            workspace=ws,
            repo=repo,
            adapter=adapter,
            approval_handler=approve_all,
        )
        outcome = await loop.start_request("Draft a release plan")
        assert outcome.status is TaskStatus.COMPLETED
        assert seen_approvals == [ApprovalActionKind.FINALIZE]
        assert len(outcome.written_artifacts) == 1
        assert outcome.written_artifacts[0].read_text(encoding="utf-8") == "# Plan\nv1\n"
        assert outcome.written_artifacts[0].is_relative_to(ws.outputs_root())
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_finalize_reject_with_feedback_triggers_revision(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    conn, repo = _open_repo(ws)
    try:
        adapter = FakeWorkerAdapter(
            by_agent={
                "strategist": [
                    json.dumps(
                        {
                            "reply": "Draft v1 ready.",
                            "action": "final",
                            "artifacts": [{"name": "doc.md", "content": "v1"}],
                        }
                    ),
                    json.dumps(
                        {
                            "reply": "Revised v2 with rollback steps.",
                            "action": "final",
                            "artifacts": [{"name": "doc.md", "content": "v2 with rollback"}],
                        }
                    ),
                ]
            }
        )
        decisions = iter(
            [
                ApprovalDecision(choice="reject", feedback="Add rollback steps."),
                ApprovalDecision(choice="approve"),
            ]
        )

        loop = OrchestrationLoop(
            workspace=ws,
            repo=repo,
            adapter=adapter,
            approval_handler=lambda _a, _t: next(decisions),
        )
        outcome = await loop.start_request("Write rollout doc")
        assert outcome.status is TaskStatus.COMPLETED
        assert len(outcome.written_artifacts) == 1
        assert outcome.written_artifacts[0].read_text(encoding="utf-8") == "v2 with rollback"
        assert "Add rollback steps." in adapter.recorded_packets[1].user_prompt
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_invalid_json_retries_once_then_succeeds_or_pauses(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    conn, repo = _open_repo(ws)
    try:
        recover_adapter = FakeWorkerAdapter(
            responses=[
                "not json at all",
                json.dumps({"reply": "Fixed JSON.", "action": "final", "artifacts": []}),
            ]
        )
        loop = OrchestrationLoop(
            workspace=ws,
            repo=repo,
            adapter=recover_adapter,
            approval_handler=lambda _a, _t: ApprovalDecision(choice="approve"),
        )
        ok_outcome = await loop.start_request("Do task 1")
        assert ok_outcome.status is TaskStatus.COMPLETED
        assert len(recover_adapter.recorded_packets) == 2
        assert "Repair required" in recover_adapter.recorded_packets[1].user_prompt

        bad_adapter = FakeWorkerAdapter(responses=["still bad", "also bad"])
        bad_loop = OrchestrationLoop(
            workspace=ws,
            repo=repo,
            adapter=bad_adapter,
            approval_handler=lambda _a, _t: ApprovalDecision(choice="approve"),
        )
        paused_outcome = await bad_loop.start_request("Do task 2")
        assert paused_outcome.status is TaskStatus.PAUSED
        assert paused_outcome.last_error is not None
        assert "invalid_output" in paused_outcome.last_error
        assert len(bad_adapter.recorded_packets) == 2
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_handoff_gate_approve_and_reject(tmp_path: Path) -> None:
    ws = _workspace(tmp_path, approval_on=frozenset({"finalize", "handoff"}))
    conn, repo = _open_repo(ws)
    try:
        adapter = FakeWorkerAdapter(
            by_agent={
                "strategist": [
                    json.dumps({"reply": "Send to critic", "action": "assign", "target": "critic"}),
                    json.dumps({"reply": "Retry handoff", "action": "assign", "target": "critic"}),
                    json.dumps({"reply": "Done", "action": "final", "artifacts": []}),
                ],
                "critic": [
                    json.dumps({"reply": "Reviewed ok", "action": "reply"}),
                ],
            }
        )
        decisions = iter(
            [
                ApprovalDecision(choice="reject", feedback="Check budget first."),
                ApprovalDecision(choice="approve"),
                ApprovalDecision(choice="approve"),
            ]
        )
        seen: list[ApprovalActionKind] = []

        def handler(approval: Approval, _task: Task) -> ApprovalDecision:
            seen.append(approval.action_kind)
            return next(decisions)

        loop = OrchestrationLoop(
            workspace=ws,
            repo=repo,
            adapter=adapter,
            approval_handler=handler,
        )
        outcome = await loop.start_request("Plan with gated handoff")
        assert outcome.status is TaskStatus.COMPLETED
        assert seen == [
            ApprovalActionKind.HANDOFF,
            ApprovalActionKind.HANDOFF,
            ApprovalActionKind.FINALIZE,
        ]
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_limit_reached_extend_finalize_draft_and_cancel(tmp_path: Path) -> None:
    ws = _workspace(
        tmp_path,
        limits=WorkspaceLimits(max_turns_per_task=1, max_hops_per_request=4),
    )
    conn, repo = _open_repo(ws)
    try:
        # Case 1: extend allows task to finish.
        ext_adapter = FakeWorkerAdapter(
            by_agent={
                "strategist": [
                    json.dumps({"reply": "Ask critic", "action": "assign", "target": "critic"}),
                    json.dumps({"reply": "Finished", "action": "final", "artifacts": []}),
                ],
                "critic": [json.dumps({"reply": "Looks good", "action": "reply"})],
            }
        )
        ext_loop = OrchestrationLoop(
            workspace=ws,
            repo=repo,
            adapter=ext_adapter,
            approval_handler=lambda a, _t: (
                ApprovalDecision(choice="extend", extra_turns=2)
                if a.action_kind is ApprovalActionKind.LIMIT_REACHED
                else ApprovalDecision(choice="approve")
            ),
        )
        ext_outcome = await ext_loop.start_request("Run with extend")
        assert ext_outcome.status is TaskStatus.COMPLETED

        # Case 2: finalize_draft completes immediately.
        fin_adapter = FakeWorkerAdapter(
            by_agent={
                "strategist": [
                    json.dumps({"reply": "Ask critic", "action": "assign", "target": "critic"}),
                ],
                "critic": [json.dumps({"reply": "Draft note", "action": "reply"})],
            }
        )
        fin_loop = OrchestrationLoop(
            workspace=ws,
            repo=repo,
            adapter=fin_adapter,
            approval_handler=lambda _a, _t: ApprovalDecision(choice="finalize_draft"),
        )
        fin_outcome = await fin_loop.start_request("Run with finalize draft")
        assert fin_outcome.status is TaskStatus.COMPLETED

        # Case 3: cancel terminates the tree.
        can_adapter = FakeWorkerAdapter(
            by_agent={
                "strategist": [
                    json.dumps({"reply": "Ask critic", "action": "assign", "target": "critic"}),
                ],
                "critic": [json.dumps({"reply": "Draft note", "action": "reply"})],
            }
        )
        can_loop = OrchestrationLoop(
            workspace=ws,
            repo=repo,
            adapter=can_adapter,
            approval_handler=lambda _a, _t: ApprovalDecision(choice="cancel"),
        )
        can_outcome = await can_loop.start_request("Run with cancel")
        assert can_outcome.status is TaskStatus.CANCELLED
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_usage_limit_429_pauses_and_resume_completes(tmp_path: Path) -> None:
    ws = _workspace(tmp_path)
    conn, repo = _open_repo(ws)
    try:
        adapter = FakeWorkerAdapter(
            responses=[
                TurnResult.failure(
                    TurnError(
                        kind=AdapterErrorKind.USAGE_LIMIT,
                        message="Router usage limit (HTTP 429)",
                        status_code=429,
                        retryable=False,
                    )
                ),
                json.dumps(
                    {"reply": "Recovered after resume.", "action": "final", "artifacts": []}
                ),
            ]
        )
        loop = OrchestrationLoop(
            workspace=ws,
            repo=repo,
            adapter=adapter,
            approval_handler=lambda _a, _t: ApprovalDecision(choice="approve"),
        )
        paused = await loop.start_request("Handle rate limit")
        assert paused.status is TaskStatus.PAUSED
        assert paused.last_error is not None and "429" in paused.last_error

        resumed = await loop.resume_task(paused.root_task_id)
        assert resumed.status is TaskStatus.COMPLETED
        assert resumed.last_error is None
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_async_approval_handler_split_create_and_state_change_callback(
    tmp_path: Path,
) -> None:
    ws = _workspace(tmp_path)
    conn, repo = _open_repo(ws)
    try:
        adapter = FakeWorkerAdapter(
            responses=[
                json.dumps(
                    {
                        "reply": "Ready for async approval.",
                        "action": "final",
                        "artifacts": [{"name": "async.md", "content": "# Async OK\n"}],
                    }
                )
            ]
        )
        gate_entered = asyncio.Event()
        decision_future: asyncio.Future[ApprovalDecision] = (
            asyncio.get_running_loop().create_future()
        )
        change_count = 0

        async def async_handler(_approval: Approval, _task: Task) -> ApprovalDecision:
            gate_entered.set()
            return await decision_future

        def on_change() -> None:
            nonlocal change_count
            change_count += 1

        loop = OrchestrationLoop(
            workspace=ws,
            repo=repo,
            adapter=adapter,
            approval_handler=async_handler,
            on_state_change=on_change,
        )
        channel, root_task = loop.create_request("Run async gate")
        runner = asyncio.create_task(loop.run_channel(channel.id, root_task.id))
        await asyncio.wait_for(gate_entered.wait(), timeout=2.0)
        assert not runner.done()
        assert change_count >= 2

        decision_future.set_result(ApprovalDecision(choice="approve"))
        outcome = await asyncio.wait_for(runner, timeout=2.0)
        assert outcome.status is TaskStatus.COMPLETED
        assert len(outcome.written_artifacts) == 1
        assert outcome.written_artifacts[0].read_text(encoding="utf-8") == "# Async OK\n"
    finally:
        conn.close()
