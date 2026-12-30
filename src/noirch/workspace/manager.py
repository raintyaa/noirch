"""Workspace inspection and scaffolding utilities for creating projects safely."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml

from noirch.workspace.loader import (
    WorkspaceConfig,
    WorkspaceLoadError,
    find_workspace_config_path,
    load_workspace,
)
from noirch.workspace.recent import noirch_home_dir

SCRATCH_WORKSPACE_NAME = "No Project"
WorkspaceTemplate = Literal["coding", "general"]
WorkspaceLayout = Literal["hidden", "root"]

DEFAULT_ARCHITECT_PROMPT = """You are the **Architect**, the lead software engineering agent
for this project.

Collaborate with `@reviewer` in the shared channel to inspect, design, implement, and verify
technical solutions inside the project directory.

## Workflow
1. Inspect existing code first using `action: "tool"` (`list_dir`, `find_files`, `grep_search`,
   `read_file`, `git_status`, `git_diff`).
2. Make surgical changes with `edit_file` (or `write_file` for new files) — file edits pause for
   human diff review when `file_write` is set to `ask`.
3. Verify changes with `run_command` (tests, lint, typecheck) before finishing.
4. Use `assign` to ask `reviewer` to critique a plan or diff, or `final` once complete.

Keep answers concise, actionable, and grounded in actual files you inspected.
"""

DEFAULT_REVIEWER_PROMPT = """You are the **Reviewer**, a senior code and architecture reviewer.

Inspect proposals and changes from `@architect` critically for correctness, security,
maintainability, and edge cases. You may read files and run `git_diff` / `grep_search` via
`action: "tool"` to verify claims against real code.

## Response Protocol
Respond with a **single JSON object** matching the schema provided by the orchestrator:
- Use `tool` to inspect files or diffs when needed.
- Use `reply` when completing an assigned subtask so ownership returns to `architect`.
- Use `final` only when you own the root task and the deliverable is ready for human approval.

Be direct, specific, and practical.
"""

DEFAULT_STRATEGIST_PROMPT = """You are the **Strategist**, the lead planning agent for this
workspace.

Collaborate with `@critic` to produce well-structured plans, drafts, and deliverables.

## Response Protocol
Respond with a **single JSON object** matching the schema provided by the orchestrator:
- Use `assign` to delegate review or analysis to `critic`.
- Use `final` once the final output is ready for human approval.
"""

DEFAULT_CRITIC_PROMPT = """You are the **Critic**, responsible for quality review and
identifying blind spots.

Challenge weak assumptions, highlight missing requirements, and suggest concrete improvements.

## Response Protocol
Respond with a **single JSON object** matching the schema provided by the orchestrator:
- Use `reply` to return feedback on an assigned subtask to `strategist`.
- Use `final` only when you own the root task and the deliverable is ready for human approval.
"""


@dataclass(frozen=True)
class _AgentTemplate:
    id: str
    name: str
    role: str
    model: str
    prompt: str


_TEMPLATES: dict[WorkspaceTemplate, tuple[str, tuple[_AgentTemplate, ...]]] = {
    "coding": (
        "architect",
        (
            _AgentTemplate(
                id="architect",
                name="Architect",
                role="Leads engineering design, planning, and final deliverables",
                model="ag/gemini-4-neon-high",
                prompt=DEFAULT_ARCHITECT_PROMPT,
            ),
            _AgentTemplate(
                id="reviewer",
                name="Reviewer",
                role="Reviews architecture, code quality, security, and edge cases",
                model="ag/claude-sonnet-5-5",
                prompt=DEFAULT_REVIEWER_PROMPT,
            ),
        ),
    ),
    "general": (
        "strategist",
        (
            _AgentTemplate(
                id="strategist",
                name="Strategist",
                role="Leads planning, synthesis, and final deliverables",
                model="ag/gemini-4-neon-high",
                prompt=DEFAULT_STRATEGIST_PROMPT,
            ),
            _AgentTemplate(
                id="critic",
                name="Critic",
                role="Reviews drafts for clarity, risks, and missing details",
                model="ag/claude-sonnet-5-5",
                prompt=DEFAULT_CRITIC_PROMPT,
            ),
        ),
    ),
}


@dataclass(frozen=True)
class WorkspaceInspection:
    """Read-only inspection summary for a candidate project directory."""

    path: Path
    exists: bool
    is_dir: bool
    has_workspace: bool
    workspace_name: str | None = None
    error: str | None = None


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=path.suffix)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def inspect_workspace_dir(target_dir: Path | str) -> WorkspaceInspection:
    """Inspect a candidate directory without mutating the filesystem."""
    raw = str(target_dir).strip()
    if not raw:
        return WorkspaceInspection(
            path=Path("."),
            exists=False,
            is_dir=False,
            has_workspace=False,
            error="Folder path must not be empty.",
        )

    path = Path(raw).expanduser().resolve()
    if not path.exists():
        return WorkspaceInspection(
            path=path,
            exists=False,
            is_dir=False,
            has_workspace=False,
        )
    if not path.is_dir():
        return WorkspaceInspection(
            path=path,
            exists=True,
            is_dir=False,
            has_workspace=False,
            error="Selected path is not a directory.",
        )

    cfg_path = find_workspace_config_path(path)
    if cfg_path is None:
        return WorkspaceInspection(
            path=path,
            exists=True,
            is_dir=True,
            has_workspace=False,
        )

    try:
        loaded = load_workspace(path)
    except WorkspaceLoadError as exc:
        return WorkspaceInspection(
            path=path,
            exists=True,
            is_dir=True,
            has_workspace=True,
            error=str(exc),
        )

    return WorkspaceInspection(
        path=loaded.root_dir,
        exists=True,
        is_dir=True,
        has_workspace=True,
        workspace_name=loaded.name,
    )


def init_workspace(
    target_dir: Path | str,
    *,
    name: str | None = None,
    template: WorkspaceTemplate = "coding",
    layout: WorkspaceLayout = "hidden",
    create_dir: bool = True,
) -> WorkspaceConfig:
    """Scaffold a new Noirch workspace inside `target_dir` and return the validated config."""
    raw = str(target_dir).strip()
    if not raw:
        raise WorkspaceLoadError("Target directory path must not be empty.")

    root = Path(raw).expanduser().resolve()
    if root.exists() and not root.is_dir():
        raise WorkspaceLoadError(f"Target path is not a directory: {root}")
    if not root.exists():
        if not create_dir:
            raise WorkspaceLoadError(f"Workspace directory not found: {root}")
        root.mkdir(parents=True, exist_ok=True)

    existing_cfg = find_workspace_config_path(root)
    if existing_cfg is not None:
        raise FileExistsError(f"Workspace already initialized in {root} ({existing_cfg.name}).")

    if template not in _TEMPLATES:
        raise WorkspaceLoadError(f"Unsupported workspace template '{template}'.")

    lead_agent, agent_templates = _TEMPLATES[template]
    workspace_name = name.strip() if name and name.strip() else (root.name or "noirch-workspace")

    if layout == "hidden":
        config_path = root / ".noirch" / "workspace.yaml"
        agents_dir = root / ".noirch" / "agents"
        rel_prefix = ".noirch/agents"
    elif layout == "root":
        config_path = root / "workspace.yaml"
        agents_dir = root / "agents"
        rel_prefix = "agents"
    else:
        raise WorkspaceLoadError(f"Unsupported workspace layout '{layout}'.")

    agents_payload: list[dict[str, str]] = []
    for agent_tpl in agent_templates:
        prompt_path = agents_dir / f"{agent_tpl.id}.md"
        _atomic_write_text(prompt_path, agent_tpl.prompt)
        agents_payload.append(
            {
                "id": agent_tpl.id,
                "name": agent_tpl.name,
                "role": agent_tpl.role,
                "prompt_file": f"{rel_prefix}/{agent_tpl.id}.md",
                "model": agent_tpl.model,
            }
        )

    yaml_data: dict[str, object] = {
        "version": 1,
        "name": workspace_name,
        "lead_agent": lead_agent,
        "approval_on": ["finalize"],
        "limits": {
            "max_turns_per_task": 8,
            "max_hops_per_request": 4,
            "packet_char_budget": 60_000,
            "turn_timeout_seconds": 120,
        },
        "tools": {
            "enabled": True,
            "read_only": "auto",
            "file_write": "ask",
            "shell_exec": "ask",
            "max_tool_steps_per_turn": 12,
            "command_timeout_seconds": 60,
        },
        "agents": agents_payload,
    }
    yaml_text = yaml.safe_dump(yaml_data, sort_keys=False, allow_unicode=True)
    _atomic_write_text(config_path, yaml_text)

    return load_workspace(root)


def scratch_workspace_dir() -> Path:
    """Return the built-in No Project scratchpad directory under NOIRCH_HOME."""
    return (noirch_home_dir() / "scratch").resolve()


def is_scratch_workspace(root_dir: Path | str) -> bool:
    """Return True when `root_dir` points to the built-in No Project scratchpad."""
    target_norm = os.path.normcase(str(Path(root_dir).expanduser().resolve()))
    scratch_norm = os.path.normcase(str(scratch_workspace_dir()))
    return target_norm == scratch_norm


def ensure_scratch_workspace() -> WorkspaceConfig:
    """Create (if missing) and load the built-in No Project scratchpad workspace."""
    target = scratch_workspace_dir()
    if find_workspace_config_path(target) is None:
        cfg = init_workspace(
            target,
            name=SCRATCH_WORKSPACE_NAME,
            template="general",
            layout="hidden",
            create_dir=True,
        )
    else:
        cfg = load_workspace(target)
    (target / "outputs").mkdir(parents=True, exist_ok=True)
    return cfg
