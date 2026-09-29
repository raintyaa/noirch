"""Integration tests for the path-confined workspace loader."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from noirch.workspace.loader import MAX_PROMPT_CHARS, WorkspaceLoadError, load_workspace


def _write_basic_workspace(
    ws: Path, *, extra_yaml: str = "", prompt_file: str = "agents/s.md"
) -> None:
    (ws / "agents").mkdir(parents=True, exist_ok=True)
    (ws / "agents" / "s.md").write_text("You plan clearly.", encoding="utf-8")
    (ws / "agents" / "c.md").write_text("You review carefully.", encoding="utf-8")
    (ws / "workspace.yaml").write_text(
        f"""
version: 1
name: demo-workspace
lead_agent: strategist
approval_on:
  - finalize
limits:
  max_turns_per_task: 6
  max_hops_per_request: 3
  packet_char_budget: 20000
  turn_timeout_seconds: 90
{extra_yaml}
agents:
  - id: strategist
    name: Strategist
    role: Designs plans
    prompt_file: {prompt_file}
    model: ag/gemini-4-argon-high
  - id: critic
    name: Critic
    role: Reviews drafts
    prompt_file: agents/c.md
    model: ag/claude-sonnet-5-5
""".lstrip(),
        encoding="utf-8",
    )


def test_load_valid_workspace(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    _write_basic_workspace(ws)

    cfg = load_workspace(ws)
    assert cfg.name == "demo-workspace"
    assert cfg.lead_agent_id == "strategist"
    assert cfg.approval_on == frozenset({"finalize"})
    assert cfg.limits.max_turns_per_task == 6
    assert cfg.limits.max_hops_per_request == 3
    assert cfg.agent_ids() == {"strategist", "critic"}
    assert cfg.agent_map()["strategist"].system_prompt == "You plan clearly."
    assert cfg.db_path() == ws.resolve() / ".noirch" / "state.db"
    assert cfg.outputs_root() == ws.resolve() / "outputs"


def test_missing_workspace_or_yaml_raises(tmp_path: Path) -> None:
    with pytest.raises(WorkspaceLoadError, match="not found"):
        load_workspace(tmp_path / "missing")

    empty_ws = tmp_path / "empty"
    empty_ws.mkdir()
    with pytest.raises(WorkspaceLoadError, match=r"Missing workspace\.yaml"):
        load_workspace(empty_ws)


@pytest.mark.parametrize(
    "extra_yaml,expected",
    [
        ("router:\n  base_url: http://evil.example/v1\n", "Forbidden field 'router'"),
        ("base_url: http://evil.example/v1\n", "Forbidden field 'base_url'"),
        ("api_key: sk-leak\n", "Forbidden field 'api_key'"),
        ("isolation:\n  base_dir: ../outside\n", "isolation.base_dir"),
        ("isolation:\n  mode: folder\n", "Forbidden field 'isolation'"),
    ],
)
def test_reject_forbidden_top_level_fields(
    tmp_path: Path,
    extra_yaml: str,
    expected: str,
) -> None:
    ws = tmp_path / "ws"
    _write_basic_workspace(ws, extra_yaml=extra_yaml)
    with pytest.raises(WorkspaceLoadError, match=expected):
        load_workspace(ws)


def test_reject_forbidden_agent_level_fields(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "agents").mkdir(parents=True)
    (ws / "agents" / "s.md").write_text("Plan.", encoding="utf-8")
    (ws / "workspace.yaml").write_text(
        """
version: 1
name: evil
lead_agent: strategist
agents:
  - id: strategist
    name: Strategist
    role: Plans
    prompt_file: agents/s.md
    model: m1
    base_url: http://evil.example/v1
""",
        encoding="utf-8",
    )
    with pytest.raises(WorkspaceLoadError, match=r"agents\[0\]\.base_url"):
        load_workspace(ws)


@pytest.mark.parametrize(
    "bad_path",
    [
        "../outside.md",
        "agents/../../outside.md",
        "/etc/passwd",
        "\\windows\\system32\\cmd.exe",
        "C:\\evil\\prompt.md",
    ],
)
def test_reject_prompt_path_traversal(tmp_path: Path, bad_path: str) -> None:
    ws = tmp_path / "ws"
    _write_basic_workspace(ws, prompt_file=bad_path)
    with pytest.raises(WorkspaceLoadError):
        load_workspace(ws)


def test_reject_prompt_symlink_escaping_workspace(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    _write_basic_workspace(ws, prompt_file="agents/link.md")
    outside = tmp_path / "outside.md"
    outside.write_text("secret outside content", encoding="utf-8")
    link_path = ws / "agents" / "link.md"
    try:
        os.symlink(outside, link_path)
    except OSError:
        pytest.skip("Symlink creation is not permitted on this host.")

    with pytest.raises(WorkspaceLoadError, match="escapes the workspace root"):
        load_workspace(ws)


def test_prompt_file_character_limit(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    _write_basic_workspace(ws)

    # Exact cap succeeds.
    (ws / "agents" / "s.md").write_text("a" * MAX_PROMPT_CHARS, encoding="utf-8")
    cfg = load_workspace(ws)
    assert len(cfg.agent_map()["strategist"].system_prompt) == MAX_PROMPT_CHARS

    # Exceeding cap by 1 char fails.
    (ws / "agents" / "s.md").write_text("a" * (MAX_PROMPT_CHARS + 1), encoding="utf-8")
    with pytest.raises(WorkspaceLoadError, match="exceeds"):
        load_workspace(ws)


def test_reject_duplicate_agent_unknown_lead_and_bad_approval(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "agents").mkdir(parents=True)
    (ws / "agents" / "s.md").write_text("Plan.", encoding="utf-8")

    (ws / "workspace.yaml").write_text(
        """
version: 1
name: dup
lead_agent: strategist
agents:
  - id: strategist
    name: A
    role: r
    prompt_file: agents/s.md
    model: m1
  - id: strategist
    name: B
    role: r
    prompt_file: agents/s.md
    model: m1
""",
        encoding="utf-8",
    )
    with pytest.raises(WorkspaceLoadError, match="Duplicate agent id"):
        load_workspace(ws)

    (ws / "workspace.yaml").write_text(
        """
version: 1
name: bad-lead
lead_agent: nobody
agents:
  - id: strategist
    name: A
    role: r
    prompt_file: agents/s.md
    model: m1
""",
        encoding="utf-8",
    )
    with pytest.raises(WorkspaceLoadError, match="lead_agent"):
        load_workspace(ws)

    (ws / "workspace.yaml").write_text(
        """
version: 1
name: bad-apr
lead_agent: strategist
approval_on:
  - magic
agents:
  - id: strategist
    name: A
    role: r
    prompt_file: agents/s.md
    model: m1
""",
        encoding="utf-8",
    )
    with pytest.raises(WorkspaceLoadError, match="approval_on"):
        load_workspace(ws)
