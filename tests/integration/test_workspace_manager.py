"""Integration tests for dual workspace config lookup, scaffolding, and recent registry."""

from __future__ import annotations

from pathlib import Path

import pytest

from noirch.workspace import (
    MAX_RECENT_WORKSPACES,
    RecentWorkspacesStore,
    WorkspaceLoadError,
    find_workspace_config_path,
    init_workspace,
    inspect_workspace_dir,
    load_workspace,
)


def test_init_workspace_hidden_coding_template(tmp_path: Path) -> None:
    target = tmp_path / "my-code-repo"
    cfg = init_workspace(target, name="My Repo", template="coding", layout="hidden")

    assert cfg.name == "My Repo"
    assert cfg.lead_agent_id == "architect"
    assert cfg.agent_ids() == {"architect", "reviewer"}
    assert (target / ".noirch" / "workspace.yaml").is_file()
    assert (target / ".noirch" / "agents" / "architect.md").is_file()
    assert (target / ".noirch" / "agents" / "reviewer.md").is_file()
    assert not (target / "workspace.yaml").exists()
    assert cfg.config_file_path() == (target / ".noirch" / "workspace.yaml").resolve()


def test_init_workspace_root_general_template(tmp_path: Path) -> None:
    target = tmp_path / "content-project"
    cfg = init_workspace(target, template="general", layout="root")

    assert cfg.name == "content-project"
    assert cfg.lead_agent_id == "strategist"
    assert cfg.agent_ids() == {"strategist", "critic"}
    assert (target / "workspace.yaml").is_file()
    assert (target / "agents" / "strategist.md").is_file()


def test_root_workspace_yaml_takes_precedence_over_hidden(tmp_path: Path) -> None:
    target = tmp_path / "dual"
    init_workspace(target, name="Hidden Name", template="coding", layout="hidden")
    (target / "workspace.yaml").write_text(
        """
version: 1
name: Root Name
lead_agent: architect
approval_on: [finalize]
agents:
  - id: architect
    name: Architect
    role: Lead
    prompt_file: .noirch/agents/architect.md
    model: ag/gemini-4-neon-high
""".strip()
        + "\n",
        encoding="utf-8",
    )

    assert find_workspace_config_path(target) == (target / "workspace.yaml").resolve()
    assert load_workspace(target).name == "Root Name"


def test_init_workspace_refuses_overwrite_and_missing_when_create_false(tmp_path: Path) -> None:
    target = tmp_path / "existing"
    init_workspace(target, name="First")

    with pytest.raises(FileExistsError):
        init_workspace(target, name="Second")

    missing = tmp_path / "does-not-exist"
    with pytest.raises(WorkspaceLoadError):
        init_workspace(missing, create_dir=False)


def test_inspect_workspace_dir_states(tmp_path: Path) -> None:
    missing = inspect_workspace_dir(tmp_path / "missing")
    assert missing.exists is False
    assert missing.has_workspace is False

    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    empty = inspect_workspace_dir(empty_dir)
    assert empty.exists is True
    assert empty.is_dir is True
    assert empty.has_workspace is False
    assert empty.error is None

    valid_dir = tmp_path / "valid"
    init_workspace(valid_dir, name="Valid App", layout="hidden")
    valid = inspect_workspace_dir(valid_dir)
    assert valid.has_workspace is True
    assert valid.workspace_name == "Valid App"
    assert valid.error is None

    broken_dir = tmp_path / "broken"
    (broken_dir / ".noirch").mkdir(parents=True)
    (broken_dir / ".noirch" / "workspace.yaml").write_text("not: [valid\n", encoding="utf-8")
    broken = inspect_workspace_dir(broken_dir)
    assert broken.has_workspace is True
    assert broken.workspace_name is None
    assert broken.error is not None


def test_recent_workspaces_store_dedupe_cap_and_corrupt_recovery(tmp_path: Path) -> None:
    store_file = tmp_path / "state" / "recent_workspaces.json"
    store = RecentWorkspacesStore(store_file)

    assert store.list_recent() == []

    # Corrupt file recovers cleanly.
    store_file.parent.mkdir(parents=True, exist_ok=True)
    store_file.write_text("{broken json", encoding="utf-8")
    assert store.list_recent() == []

    first = init_workspace(tmp_path / "ws-0", name="WS 0")
    store.record(first)
    second = init_workspace(tmp_path / "ws-1", name="WS 1")
    store.record(second)
    # Re-recording first moves it back to index 0 without duplicating.
    recent = store.record(first)
    assert [item.name for item in recent] == ["WS 0", "WS 1"]
    assert all(item.exists for item in recent)

    # Cap at MAX_RECENT_WORKSPACES.
    for idx in range(2, MAX_RECENT_WORKSPACES + 4):
        ws = init_workspace(tmp_path / f"ws-{idx}", name=f"WS {idx}")
        store.record(ws)
    capped = store.list_recent()
    assert len(capped) == MAX_RECENT_WORKSPACES
    assert capped[0].name == f"WS {MAX_RECENT_WORKSPACES + 3}"

    # Remove entry.
    after_remove = store.remove(capped[0].path)
    assert len(after_remove) == MAX_RECENT_WORKSPACES - 1
