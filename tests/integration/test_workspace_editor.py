"""Integration tests for safe workspace agent, prompt, and settings editing."""

from __future__ import annotations

from pathlib import Path

import pytest

from noirch.workspace import (
    MAX_PROMPT_CHARS,
    WorkspaceLoadError,
    delete_agent,
    get_agent_detail,
    init_workspace,
    load_workspace,
    save_agent,
    update_agent_partial,
    update_workspace_settings,
)


@pytest.mark.parametrize("layout", ["hidden", "root"])
def test_agent_crud_and_prompt_cleanup(tmp_path: Path, layout: str) -> None:
    ws_dir = tmp_path / f"ws-{layout}"
    expected_layout = "hidden" if layout == "hidden" else "root"
    init_workspace(ws_dir, name="Studio Test", template="coding", layout=expected_layout)

    updated = save_agent(
        ws_dir,
        agent_id="tester",
        name="Tester",
        role="Writes focused regression tests",
        model="cx/gpt-6-luna",
        system_prompt="Focus on edge cases and regressions.",
        is_new=True,
    )
    assert "tester" in updated.agent_ids()

    detail = get_agent_detail(ws_dir, "tester")
    assert detail.model == "cx/gpt-6-luna"
    assert detail.system_prompt == "Focus on edge cases and regressions."
    prompt_path = ws_dir / detail.prompt_file
    assert prompt_path.is_file()

    # Partial update preserves prompt text.
    patched = update_agent_partial(ws_dir, "tester", model="oc/deepseek-v4.1-flash-free")
    assert patched.agent_map()["tester"].model == "oc/deepseek-v4.1-flash-free"
    assert get_agent_detail(ws_dir, "tester").system_prompt == detail.system_prompt

    # Delete removes agent and unreferenced prompt file.
    after_delete = delete_agent(ws_dir, "tester")
    assert "tester" not in after_delete.agent_ids()
    assert not prompt_path.exists()


def test_editor_validation_and_rollback_safety(tmp_path: Path) -> None:
    ws_dir = tmp_path / "safe-ws"
    init_workspace(ws_dir, name="Safe WS", template="coding", layout="hidden")
    cfg_path = ws_dir / ".noirch" / "workspace.yaml"
    before = cfg_path.read_text(encoding="utf-8")

    # Duplicate agent ID refused.
    with pytest.raises(FileExistsError):
        save_agent(
            ws_dir,
            agent_id="architect",
            name="Dup",
            role="Dup",
            model="cx/gpt-6-luna",
            system_prompt="dup",
            is_new=True,
        )

    # Oversized prompt refused.
    with pytest.raises(WorkspaceLoadError):
        save_agent(
            ws_dir,
            agent_id="big",
            name="Big",
            role="Big",
            model="cx/gpt-6-luna",
            system_prompt="x" * (MAX_PROMPT_CHARS + 1),
            is_new=True,
        )

    # Deleting lead agent refused.
    with pytest.raises(WorkspaceLoadError):
        delete_agent(ws_dir, "architect")

    # Invalid approval trigger refused without corrupting workspace.yaml.
    with pytest.raises(WorkspaceLoadError):
        update_workspace_settings(ws_dir, approval_on=["invalid_trigger"])
    assert cfg_path.read_text(encoding="utf-8") == before

    # Valid settings update persists cleanly.
    updated = update_workspace_settings(
        ws_dir,
        name="Renamed WS",
        lead_agent="reviewer",
        approval_on=["finalize", "handoff"],
        max_turns_per_task=12,
        max_hops_per_request=6,
    )
    assert updated.name == "Renamed WS"
    assert updated.lead_agent_id == "reviewer"
    assert updated.approval_on == frozenset({"finalize", "handoff"})
    assert updated.limits.max_turns_per_task == 12
    assert load_workspace(ws_dir).limits.max_hops_per_request == 6


def test_editor_tools_permissions_round_trip_and_rollback(tmp_path: Path) -> None:
    ws_dir = tmp_path / "tools-ws"
    init_workspace(ws_dir, name="Tools WS", template="coding", layout="hidden")
    cfg_path = ws_dir / ".noirch" / "workspace.yaml"
    before = cfg_path.read_text(encoding="utf-8")

    # Invalid permission mode rolls back without corrupting config.
    with pytest.raises(WorkspaceLoadError):
        update_workspace_settings(ws_dir, tools_shell_exec="yolo")
    assert cfg_path.read_text(encoding="utf-8") == before

    updated = update_workspace_settings(
        ws_dir,
        tools_enabled=True,
        tools_read_only="auto",
        tools_file_write="auto",
        tools_shell_exec="deny",
        max_tool_steps_per_turn=20,
        command_timeout_seconds=90,
    )
    assert updated.tools.file_write.value == "auto"
    assert updated.tools.shell_exec.value == "deny"
    assert updated.tools.max_tool_steps_per_turn == 20
    assert updated.tools.command_timeout_seconds == 90
