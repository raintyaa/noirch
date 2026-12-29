"""Unit tests for pure domain tool schemas, permissions, and prompt harness instructions."""

from __future__ import annotations

import json

import pytest

from noirch.domain import (
    KNOWN_TOOL_NAMES,
    TOOL_CATEGORIES,
    AgentAction,
    AgentOutputError,
    AgentSpec,
    Channel,
    ChannelStatus,
    Task,
    TaskStatus,
    ToolPermissionMode,
    ToolPermissions,
    WorkspaceLimits,
    build_context_packet,
    evaluate_tool_permission,
    parse_agent_output,
)


def test_parse_valid_tool_action_with_multiple_calls() -> None:
    raw = json.dumps(
        {
            "reply": "Inspecting project layout and reading config.",
            "action": "tool",
            "target": None,
            "artifacts": [],
            "tool_calls": [
                {"tool": "list_dir", "args": {"path": "."}},
                {"tool": "read_file", "args": {"path": "README.md", "start_line": 1}},
            ],
        }
    )
    parsed = parse_agent_output(raw, sender_id="architect", valid_agent_ids={"architect"})
    assert parsed.action is AgentAction.TOOL
    assert [c.tool for c in parsed.tool_calls] == ["list_dir", "read_file"]


@pytest.mark.parametrize(
    "raw",
    [
        json.dumps(
            {"reply": "bad", "action": "tool", "target": None, "artifacts": [], "tool_calls": []}
        ),
        json.dumps(
            {
                "reply": "unknown",
                "action": "tool",
                "target": None,
                "artifacts": [],
                "tool_calls": [{"tool": "rm_rf_root", "args": {}}],
            }
        ),
        json.dumps(
            {
                "reply": "target set",
                "action": "tool",
                "target": "reviewer",
                "artifacts": [],
                "tool_calls": [{"tool": "list_dir", "args": {}}],
            }
        ),
        json.dumps(
            {
                "reply": "tool on final",
                "action": "final",
                "target": None,
                "artifacts": [],
                "tool_calls": [{"tool": "list_dir", "args": {}}],
            }
        ),
    ],
)
def test_invalid_tool_outputs_rejected(raw: str) -> None:
    with pytest.raises(AgentOutputError):
        parse_agent_output(
            raw,
            sender_id="architect",
            valid_agent_ids={"architect", "reviewer"},
        )


def test_tool_permission_matrix_covers_all_known_tools() -> None:
    assert set(TOOL_CATEGORIES.keys()) == KNOWN_TOOL_NAMES
    defaults = ToolPermissions()
    assert evaluate_tool_permission("read_file", defaults) is ToolPermissionMode.AUTO
    assert evaluate_tool_permission("grep_search", defaults) is ToolPermissionMode.AUTO
    assert evaluate_tool_permission("git_status", defaults) is ToolPermissionMode.AUTO
    assert evaluate_tool_permission("edit_file", defaults) is ToolPermissionMode.ASK
    assert evaluate_tool_permission("write_file", defaults) is ToolPermissionMode.ASK
    assert evaluate_tool_permission("delete_file", defaults) is ToolPermissionMode.ASK
    assert evaluate_tool_permission("run_command", defaults) is ToolPermissionMode.ASK
    assert evaluate_tool_permission("nonexistent", defaults) is ToolPermissionMode.DENY

    disabled = ToolPermissions(enabled=False)
    assert evaluate_tool_permission("read_file", disabled) is ToolPermissionMode.DENY


def test_context_packet_includes_tool_contract_only_when_enabled() -> None:
    agent = AgentSpec(
        id="architect",
        name="Architect",
        role="Lead engineer",
        model="ag/gemini-4-neon-high",
        system_prompt="Build carefully.",
    )
    channel = Channel(
        id="ch-1",
        workspace_name="demo",
        lead_agent_id="architect",
        status=ChannelStatus.ACTIVE,
        created_at="2026-12-29T00:00:00Z",
    )
    task = Task(
        id="task-1",
        channel_id="ch-1",
        parent_task_id=None,
        owner_agent_id="architect",
        status=TaskStatus.RUNNING,
        turn_count=0,
        hop_count=0,
        attempts=0,
        last_error=None,
        isolation_path=None,
        created_at="2026-12-29T00:00:00Z",
        updated_at="2026-12-29T00:00:00Z",
    )
    without_tools = build_context_packet(
        channel=channel,
        task=task,
        agent=agent,
        teammates=[agent],
        messages=[],
        limits=WorkspaceLimits(),
        tools_enabled=False,
    )
    with_tools = build_context_packet(
        channel=channel,
        task=task,
        agent=agent,
        teammates=[agent],
        messages=[],
        limits=WorkspaceLimits(),
        tools_enabled=True,
    )
    assert "Native coding tool harness" not in without_tools.system_prompt
    assert "Native coding tool harness" in with_tools.system_prompt
    assert "edit_file" in with_tools.system_prompt
    assert "run_command" in with_tools.system_prompt
