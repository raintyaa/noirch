"""Integration tests for multi-step native tool-use loop and approval gates."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from noirch.adapters.fake import FakeWorkerAdapter
from noirch.domain.models import Approval, ApprovalActionKind, Task
from noirch.runtime.loop import ApprovalDecision, OrchestrationLoop
from noirch.store.db import initialize_database, open_database
from noirch.store.repository import StateRepository
from noirch.workspace import init_workspace, update_workspace_settings


@pytest.mark.asyncio
async def test_multi_step_tool_harness_auto_reject_approve_and_shell(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws_dir = tmp_path / "code-proj"
    ws = init_workspace(ws_dir, name="Harness Proj", template="coding", layout="hidden")
    sample = ws_dir / "hello.py"
    sample.write_text("VALUE = 1\n", encoding="utf-8")
    monkeypatch.setenv("NOIRCH_ROUTER_API_KEY", "sk-harness-secret-123")

    py = sys.executable
    steps = [
        # Step 1: auto read-only inspect
        json.dumps(
            {
                "reply": "Inspecting project.",
                "action": "tool",
                "target": None,
                "artifacts": [],
                "tool_calls": [
                    {"tool": "list_dir", "args": {"path": "."}},
                    {"tool": "read_file", "args": {"path": "hello.py"}},
                ],
            }
        ),
        # Step 2: propose edit (human will reject with feedback)
        json.dumps(
            {
                "reply": "Updating VALUE to 99.",
                "action": "tool",
                "target": None,
                "artifacts": [],
                "tool_calls": [
                    {
                        "tool": "edit_file",
                        "args": {
                            "path": "hello.py",
                            "target": "VALUE = 1",
                            "replacement": "VALUE = 99",
                        },
                    }
                ],
            }
        ),
        # Step 3: revised edit (human will approve)
        json.dumps(
            {
                "reply": "Updating VALUE to 42 as requested.",
                "action": "tool",
                "target": None,
                "artifacts": [],
                "tool_calls": [
                    {
                        "tool": "edit_file",
                        "args": {
                            "path": "hello.py",
                            "target": "VALUE = 1",
                            "replacement": "VALUE = 42",
                        },
                    }
                ],
            }
        ),
        # Step 4: run command verifying VALUE and secret stripping
        json.dumps(
            {
                "reply": "Running check command.",
                "action": "tool",
                "target": None,
                "artifacts": [],
                "tool_calls": [
                    {
                        "tool": "run_command",
                        "args": {
                            "command": (
                                f'"{py}" -c "import os, hello; '
                                "print('V=' + str(hello.VALUE)); "
                                "print('K=' + str(os.environ.get('NOIRCH_ROUTER_API_KEY')))\""
                            )
                        },
                    }
                ],
            }
        ),
        # Step 5: final
        json.dumps(
            {
                "reply": "Updated hello.py to VALUE = 42 and verified.",
                "action": "final",
                "target": None,
                "artifacts": [],
            }
        ),
    ]

    adapter = FakeWorkerAdapter(responses=steps)
    seen_approvals: list[Approval] = []
    tool_decisions = iter(
        [
            ApprovalDecision(choice="reject", feedback="Set VALUE = 42 instead."),
            ApprovalDecision(choice="approve"),
            ApprovalDecision(choice="approve"),
        ]
    )

    def _approve(approval: Approval, _task: Task) -> ApprovalDecision:
        seen_approvals.append(approval)
        if approval.action_kind is ApprovalActionKind.TOOL_EXEC:
            return next(tool_decisions)
        return ApprovalDecision(choice="approve")

    conn = open_database(ws.db_path())
    try:
        initialize_database(conn)
        repo = StateRepository(conn)
        loop = OrchestrationLoop(
            workspace=ws,
            repo=repo,
            adapter=adapter,
            approval_handler=_approve,
        )
        outcome = await loop.start_request("Update hello.py and verify it.")

        assert outcome.status.value == "completed"
        assert sample.read_text(encoding="utf-8") == "VALUE = 42\n"
        assert [a.action_kind for a in seen_approvals] == [
            ApprovalActionKind.TOOL_EXEC,
            ApprovalActionKind.TOOL_EXEC,
            ApprovalActionKind.TOOL_EXEC,
            ApprovalActionKind.FINALIZE,
        ]
        # Rejected diff preview contained VALUE = 99
        assert "+VALUE = 99" in seen_approvals[0].payload_json
        # Next model packet saw the auto read_file output and rejection feedback
        assert "1: VALUE = 1" in adapter.recorded_packets[1].user_prompt
        assert "Set VALUE = 42 instead." in adapter.recorded_packets[2].user_prompt
        # Final packet saw verified shell output with secret stripped
        assert "V=42" in adapter.recorded_packets[4].user_prompt
        assert "K=None" in adapter.recorded_packets[4].user_prompt

        events = repo.list_events(outcome.channel_id)
        event_types = {ev.type for ev in events}
        assert "tool_call_requested" in event_types
        assert "tool_call_executed" in event_types
        assert "tool_call_approved" in event_types
        assert "tool_call_denied" in event_types
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_deny_policy_blocks_shell_exec_without_prompting(tmp_path: Path) -> None:
    ws_dir = tmp_path / "deny-proj"
    init_workspace(ws_dir, name="Deny Proj", template="coding", layout="hidden")
    ws = update_workspace_settings(ws_dir, tools_shell_exec="deny")

    steps = [
        json.dumps(
            {
                "reply": "Trying shell command.",
                "action": "tool",
                "target": None,
                "artifacts": [],
                "tool_calls": [{"tool": "run_command", "args": {"command": "echo hi"}}],
            }
        ),
        json.dumps(
            {
                "reply": "Shell is denied, concluding.",
                "action": "final",
                "target": None,
                "artifacts": [],
            }
        ),
    ]
    adapter = FakeWorkerAdapter(responses=steps)
    approvals_seen: list[ApprovalActionKind] = []

    def _approve(approval: Approval, _task: Task) -> ApprovalDecision:
        approvals_seen.append(approval.action_kind)
        return ApprovalDecision(choice="approve")

    conn = open_database(ws.db_path())
    try:
        initialize_database(conn)
        repo = StateRepository(conn)
        loop = OrchestrationLoop(
            workspace=ws,
            repo=repo,
            adapter=adapter,
            approval_handler=_approve,
        )
        outcome = await loop.start_request("Run echo.")
        assert outcome.status.value == "completed"
        assert approvals_seen == [ApprovalActionKind.FINALIZE]
        assert "DENIED" in adapter.recorded_packets[1].user_prompt
    finally:
        conn.close()
