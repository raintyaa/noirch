"""Path-confined loader for external Noirch workspace configurations."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Literal, cast

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from noirch.domain.models import (
    AgentSpec,
    ToolPermissionMode,
    ToolPermissions,
    WorkspaceLimits,
)

DEFAULT_ACTIVE_RULES: tuple[str, ...] = ("builtin:natural-team", "builtin:token-saver")

MAX_PROMPT_CHARS = 20_000
ALLOWED_APPROVAL_TRIGGERS = frozenset({"finalize", "handoff"})
FORBIDDEN_TOP_LEVEL_KEYS = frozenset(
    {"router", "base_url", "api_key", "router_url", "router_api_key"}
)
FORBIDDEN_AGENT_KEYS = frozenset({"router", "base_url", "api_key"})

_AGENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


class WorkspaceLoadError(ValueError):
    """Raised when a workspace directory or `workspace.yaml` fails validation."""


@dataclass(frozen=True)
class WorkspaceConfig:
    """Validated workspace definition loaded from an external project folder."""

    root_dir: Path
    name: str
    lead_agent_id: str
    approval_on: frozenset[str]
    limits: WorkspaceLimits
    agents: tuple[AgentSpec, ...]
    tools: ToolPermissions = field(default_factory=ToolPermissions)
    active_rules: tuple[str, ...] = DEFAULT_ACTIVE_RULES
    active_skills: tuple[str, ...] = ()

    def agent_map(self) -> dict[str, AgentSpec]:
        return {agent.id: agent for agent in self.agents}

    def agent_ids(self) -> set[str]:
        return {agent.id for agent in self.agents}

    def db_path(self) -> Path:
        return self.root_dir / ".noirch" / "state.db"

    def outputs_root(self) -> Path:
        return self.root_dir / "outputs"

    def config_file_path(self) -> Path:
        return find_workspace_config_path(self.root_dir) or (self.root_dir / "workspace.yaml")


def find_workspace_config_path(root: Path) -> Path | None:
    """Locate `workspace.yaml` at the workspace root or under `.noirch/workspace.yaml`."""
    root_resolved = root.resolve()
    candidates = (root_resolved / "workspace.yaml", root_resolved / ".noirch" / "workspace.yaml")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


class _LimitsYaml(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_turns_per_task: int = Field(default=8, gt=0)
    max_hops_per_request: int = Field(default=4, gt=0)
    packet_char_budget: int = Field(default=60_000, ge=1000)
    turn_timeout_seconds: int = Field(default=120, gt=0)


class _ToolsYaml(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    read_only: Literal["auto", "ask", "deny"] = "auto"
    file_write: Literal["auto", "ask", "deny"] = "ask"
    shell_exec: Literal["auto", "ask", "deny"] = "ask"
    max_tool_steps_per_turn: int = Field(default=12, ge=1, le=50)
    command_timeout_seconds: int = Field(default=60, ge=5, le=600)


class _AgentYaml(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    role: str
    prompt_file: str
    model: str
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)

    @field_validator("id")
    @classmethod
    def validate_agent_id(cls, value: str) -> str:
        if not _AGENT_ID_RE.match(value):
            raise ValueError(
                f"Invalid agent id '{value}': use letters, digits, '_' or '-' (max 64 chars)."
            )
        return value

    @field_validator("name", "role", "prompt_file", "model")
    @classmethod
    def validate_non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must not be empty.")
        return value.strip()


class _WorkspaceYaml(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1]
    name: str
    lead_agent: str
    approval_on: list[str] = Field(default_factory=lambda: ["finalize"])
    limits: _LimitsYaml = Field(default_factory=_LimitsYaml)
    tools: _ToolsYaml = Field(default_factory=_ToolsYaml)
    active_rules: list[str] = Field(default_factory=lambda: list(DEFAULT_ACTIVE_RULES))
    active_skills: list[str] = Field(default_factory=list)
    agents: list[_AgentYaml]

    @field_validator("name", "lead_agent")
    @classmethod
    def validate_non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must not be empty.")
        return value.strip()


def resolve_confined_path(root: Path, rel_path: str, *, field_name: str) -> Path:
    """Resolve `rel_path` strictly inside `root`, blocking traversal and escaping symlinks."""
    if not rel_path or not rel_path.strip():
        raise WorkspaceLoadError(f"'{field_name}' must not be empty.")

    cleaned = rel_path.strip()
    if cleaned.startswith(("/", "\\")) or Path(cleaned).is_absolute():
        raise WorkspaceLoadError(
            f"Path '{rel_path}' in '{field_name}' must be relative to the workspace root."
        )
    if ":" in cleaned:
        raise WorkspaceLoadError(
            f"Path '{rel_path}' in '{field_name}' must not contain a drive prefix (':')."
        )

    posix_parts = PurePosixPath(cleaned.replace("\\", "/")).parts
    if ".." in posix_parts:
        raise WorkspaceLoadError(
            f"Path '{rel_path}' in '{field_name}' must not contain parent traversal ('..')."
        )

    root_resolved = root.resolve()
    candidate = (root_resolved / cleaned).resolve()
    if not candidate.is_relative_to(root_resolved):
        raise WorkspaceLoadError(f"Path '{rel_path}' in '{field_name}' escapes the workspace root.")
    return candidate


def _reject_forbidden_fields(raw_data: dict[object, object]) -> None:
    for key in raw_data:
        if isinstance(key, str) and key in FORBIDDEN_TOP_LEVEL_KEYS:
            raise WorkspaceLoadError(
                f"Forbidden field '{key}' in workspace.yaml: router settings come from host env."
            )

    isolation_val = raw_data.get("isolation")
    if isinstance(isolation_val, dict):
        iso_dict = cast(dict[object, object], isolation_val)
        if "base_dir" in iso_dict:
            raise WorkspaceLoadError(
                "Forbidden field 'isolation.base_dir' in workspace.yaml: "
                "outputs are always confined under '<workspace>/outputs/'."
            )
    if "isolation" in raw_data:
        raise WorkspaceLoadError(
            "Forbidden field 'isolation' in workspace.yaml: "
            "folder isolation is fixed under '<workspace>/outputs/' in v1.0."
        )

    raw_agents = raw_data.get("agents")
    if isinstance(raw_agents, list):
        agents_list = cast(list[object], raw_agents)
        for idx, item in enumerate(agents_list):
            if not isinstance(item, dict):
                continue
            item_dict = cast(dict[object, object], item)
            for key in item_dict:
                if isinstance(key, str) and key in FORBIDDEN_AGENT_KEYS:
                    raise WorkspaceLoadError(
                        f"Forbidden field 'agents[{idx}].{key}' in workspace.yaml: "
                        "router settings come from host env."
                    )


def _format_validation_error(exc: ValidationError) -> str:
    parts: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(item) for item in err["loc"])
        msg = err["msg"]
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts)


def load_workspace(workspace_dir: Path | str) -> WorkspaceConfig:
    """Load, validate, and confine an external workspace configuration."""
    root = Path(workspace_dir).resolve()
    if not root.is_dir():
        raise WorkspaceLoadError(f"Workspace directory not found: {root}")

    config_path = find_workspace_config_path(root)
    if config_path is None:
        raise WorkspaceLoadError(f"Missing workspace.yaml in {root}")
    if not config_path.resolve().is_relative_to(root):
        raise WorkspaceLoadError("workspace.yaml must not be a symlink escaping workspace root.")

    try:
        raw_text = config_path.read_text(encoding="utf-8")
        raw_obj: object = yaml.safe_load(raw_text)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise WorkspaceLoadError(f"Failed to read workspace.yaml: {exc}") from exc

    if not isinstance(raw_obj, dict):
        raise WorkspaceLoadError("workspace.yaml must contain a YAML mapping at the top level.")

    raw_data = cast(dict[object, object], raw_obj)
    _reject_forbidden_fields(raw_data)

    try:
        parsed = _WorkspaceYaml.model_validate(raw_data)
    except ValidationError as exc:
        raise WorkspaceLoadError(
            f"Invalid workspace.yaml: {_format_validation_error(exc)}"
        ) from exc

    if not parsed.agents:
        raise WorkspaceLoadError("workspace.yaml must define at least one agent.")

    seen_ids: set[str] = set()
    for agent_cfg in parsed.agents:
        if agent_cfg.id in seen_ids:
            raise WorkspaceLoadError(f"Duplicate agent id '{agent_cfg.id}' in workspace.yaml.")
        seen_ids.add(agent_cfg.id)

    if parsed.lead_agent not in seen_ids:
        raise WorkspaceLoadError(
            f"lead_agent '{parsed.lead_agent}' does not match any defined agent id."
        )

    approval_on: set[str] = set()
    for trigger in parsed.approval_on:
        if trigger not in ALLOWED_APPROVAL_TRIGGERS:
            allowed = ", ".join(sorted(ALLOWED_APPROVAL_TRIGGERS))
            raise WorkspaceLoadError(
                f"Invalid approval_on entry '{trigger}'. Allowed values: {allowed}."
            )
        approval_on.add(trigger)

    agents: list[AgentSpec] = []
    for agent_cfg in parsed.agents:
        prompt_path = resolve_confined_path(
            root,
            agent_cfg.prompt_file,
            field_name=f"agents.{agent_cfg.id}.prompt_file",
        )
        if not prompt_path.is_file():
            raise WorkspaceLoadError(
                f"Prompt file not found for agent '{agent_cfg.id}': {agent_cfg.prompt_file}"
            )
        try:
            prompt_text = prompt_path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise WorkspaceLoadError(
                f"Failed to read prompt file '{agent_cfg.prompt_file}' "
                f"for agent '{agent_cfg.id}': {exc}"
            ) from exc

        if len(prompt_text) > MAX_PROMPT_CHARS:
            raise WorkspaceLoadError(
                f"Prompt file '{agent_cfg.prompt_file}' for agent '{agent_cfg.id}' "
                f"exceeds {MAX_PROMPT_CHARS:,} characters ({len(prompt_text):,})."
            )

        agents.append(
            AgentSpec(
                id=agent_cfg.id,
                name=agent_cfg.name,
                role=agent_cfg.role,
                model=agent_cfg.model,
                system_prompt=prompt_text,
                temperature=agent_cfg.temperature,
            )
        )

    limits = WorkspaceLimits(
        max_turns_per_task=parsed.limits.max_turns_per_task,
        max_hops_per_request=parsed.limits.max_hops_per_request,
        packet_char_budget=parsed.limits.packet_char_budget,
        turn_timeout_seconds=parsed.limits.turn_timeout_seconds,
    )
    tools = ToolPermissions(
        enabled=parsed.tools.enabled,
        read_only=ToolPermissionMode(parsed.tools.read_only),
        file_write=ToolPermissionMode(parsed.tools.file_write),
        shell_exec=ToolPermissionMode(parsed.tools.shell_exec),
        max_tool_steps_per_turn=parsed.tools.max_tool_steps_per_turn,
        command_timeout_seconds=parsed.tools.command_timeout_seconds,
    )

    return WorkspaceConfig(
        root_dir=root,
        name=parsed.name,
        lead_agent_id=parsed.lead_agent,
        approval_on=frozenset(approval_on),
        limits=limits,
        agents=tuple(agents),
        tools=tools,
        active_rules=tuple(dict.fromkeys(r.strip() for r in parsed.active_rules if r.strip())),
        active_skills=tuple(dict.fromkeys(s.strip() for s in parsed.active_skills if s.strip())),
    )
