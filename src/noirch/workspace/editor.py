"""Safe workspace editor for agents, Markdown prompts, and execution policy."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import yaml

from noirch.workspace.loader import (
    ALLOWED_APPROVAL_TRIGGERS,
    MAX_PROMPT_CHARS,
    WorkspaceConfig,
    WorkspaceLoadError,
    find_workspace_config_path,
    load_workspace,
    resolve_confined_path,
)
from noirch.workspace.manager import _atomic_write_text  # pyright: ignore[reportPrivateUsage]

_AGENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


@dataclass(frozen=True)
class AgentDetail:
    """Full agent definition including confined prompt path and Markdown text."""

    id: str
    name: str
    role: str
    model: str
    prompt_file: str
    system_prompt: str
    temperature: float | None = None


def _load_raw_workspace_yaml(workspace_dir: Path | str) -> tuple[Path, Path, dict[str, object]]:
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

    data: dict[str, object] = {}
    for key, val in cast(dict[object, object], raw_obj).items():
        if isinstance(key, str):
            data[key] = val
    return root, config_path, data


def _extract_agents_list(raw_data: dict[str, object]) -> list[dict[str, object]]:
    raw_agents = raw_data.get("agents")
    if not isinstance(raw_agents, list):
        return []
    result: list[dict[str, object]] = []
    for item in cast(list[object], raw_agents):
        if isinstance(item, dict):
            entry: dict[str, object] = {}
            for key, val in cast(dict[object, object], item).items():
                if isinstance(key, str):
                    entry[key] = val
            result.append(entry)
    return result


def _default_prompt_rel_path(config_path: Path, agent_id: str) -> str:
    if config_path.parent.name == ".noirch":
        return f".noirch/agents/{agent_id}.md"
    return f"agents/{agent_id}.md"


def _write_and_validate(
    config_path: Path,
    raw_data: dict[str, object],
    root: Path,
) -> WorkspaceConfig:
    previous_text = config_path.read_text(encoding="utf-8")
    new_text = yaml.safe_dump(raw_data, sort_keys=False, allow_unicode=True)
    _atomic_write_text(config_path, new_text)
    try:
        return load_workspace(root)
    except WorkspaceLoadError:
        _atomic_write_text(config_path, previous_text)
        raise


def get_agent_detail(workspace_dir: Path | str, agent_id: str) -> AgentDetail:
    """Return full agent metadata and confined Markdown system prompt."""
    root, _config_path, raw_data = _load_raw_workspace_yaml(workspace_dir)
    agents = _extract_agents_list(raw_data)
    match = next((item for item in agents if item.get("id") == agent_id), None)
    if match is None:
        raise KeyError(f"Agent '{agent_id}' not found.")

    prompt_file = str(match.get("prompt_file", ""))
    prompt_path = resolve_confined_path(
        root,
        prompt_file,
        field_name=f"agents.{agent_id}.prompt_file",
    )
    if not prompt_path.is_file():
        raise WorkspaceLoadError(f"Prompt file not found for agent '{agent_id}': {prompt_file}")

    try:
        system_prompt = prompt_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise WorkspaceLoadError(f"Failed reading prompt file '{prompt_file}': {exc}") from exc

    raw_temp = match.get("temperature")
    parsed_temp: float | None = None
    if isinstance(raw_temp, (int, float)) and not isinstance(raw_temp, bool):
        parsed_temp = float(raw_temp)

    return AgentDetail(
        id=str(match["id"]),
        name=str(match["name"]),
        role=str(match["role"]),
        model=str(match["model"]),
        prompt_file=prompt_file,
        system_prompt=system_prompt,
        temperature=parsed_temp,
    )


def _validate_agent_fields(
    *,
    agent_id: str,
    name: str,
    role: str,
    model: str,
    system_prompt: str,
) -> tuple[str, str, str, str]:
    clean_id = agent_id.strip()
    if not _AGENT_ID_RE.match(clean_id):
        raise WorkspaceLoadError(
            f"Invalid agent id '{agent_id}': use letters, digits, '_' or '-' (max 64 chars)."
        )
    clean_name = name.strip()
    clean_role = role.strip()
    clean_model = model.strip()
    if not clean_name:
        raise WorkspaceLoadError("Agent name must not be empty.")
    if not clean_role:
        raise WorkspaceLoadError("Agent role must not be empty.")
    if not clean_model:
        raise WorkspaceLoadError("Agent model must not be empty.")
    if len(system_prompt) > MAX_PROMPT_CHARS:
        raise WorkspaceLoadError(
            f"System prompt exceeds {MAX_PROMPT_CHARS:,} characters ({len(system_prompt):,})."
        )
    return clean_id, clean_name, clean_role, clean_model


def save_agent(
    workspace_dir: Path | str,
    *,
    agent_id: str,
    name: str,
    role: str,
    model: str,
    system_prompt: str,
    temperature: float | None = None,
    is_new: bool = False,
) -> WorkspaceConfig:
    """Create or update a workspace agent and its confined Markdown prompt file."""
    clean_id, clean_name, clean_role, clean_model = _validate_agent_fields(
        agent_id=agent_id,
        name=name,
        role=role,
        model=model,
        system_prompt=system_prompt,
    )
    root, config_path, raw_data = _load_raw_workspace_yaml(workspace_dir)
    agents = _extract_agents_list(raw_data)
    existing_idx = next(
        (idx for idx, item in enumerate(agents) if item.get("id") == clean_id),
        None,
    )

    if is_new and existing_idx is not None:
        raise FileExistsError(f"Agent '{clean_id}' already exists in workspace.")
    if not is_new and existing_idx is None:
        raise KeyError(f"Agent '{clean_id}' not found.")

    if existing_idx is None:
        prompt_rel = _default_prompt_rel_path(config_path, clean_id)
    else:
        prompt_rel = str(agents[existing_idx].get("prompt_file", ""))

    prompt_path = resolve_confined_path(
        root,
        prompt_rel,
        field_name=f"agents.{clean_id}.prompt_file",
    )
    _atomic_write_text(prompt_path, system_prompt)

    if temperature is not None and not (0.0 <= temperature <= 2.0):
        raise WorkspaceLoadError("Agent temperature must be between 0.0 and 2.0.")

    entry: dict[str, object] = {
        "id": clean_id,
        "name": clean_name,
        "role": clean_role,
        "prompt_file": prompt_rel,
        "model": clean_model,
    }
    if temperature is not None:
        entry["temperature"] = temperature
    if existing_idx is None:
        agents.append(entry)
    else:
        agents[existing_idx] = entry

    raw_data["agents"] = agents
    return _write_and_validate(config_path, raw_data, root)


def update_agent_partial(
    workspace_dir: Path | str,
    agent_id: str,
    *,
    name: str | None = None,
    role: str | None = None,
    model: str | None = None,
    system_prompt: str | None = None,
    temperature: float | None = None,
    update_temperature: bool = False,
) -> WorkspaceConfig:
    """Update one or more fields of an existing agent while preserving omitted fields."""
    detail = get_agent_detail(workspace_dir, agent_id)
    next_temp = temperature if update_temperature else detail.temperature
    return save_agent(
        workspace_dir,
        agent_id=detail.id,
        name=name if name is not None else detail.name,
        role=role if role is not None else detail.role,
        model=model if model is not None else detail.model,
        system_prompt=system_prompt if system_prompt is not None else detail.system_prompt,
        temperature=next_temp,
        is_new=False,
    )


def delete_agent(workspace_dir: Path | str, agent_id: str) -> WorkspaceConfig:
    """Delete a non-lead workspace agent and remove its unreferenced prompt file."""
    root, config_path, raw_data = _load_raw_workspace_yaml(workspace_dir)
    agents = _extract_agents_list(raw_data)
    target = next((item for item in agents if item.get("id") == agent_id), None)
    if target is None:
        raise KeyError(f"Agent '{agent_id}' not found.")

    if len(agents) <= 1:
        raise WorkspaceLoadError("Cannot delete the last remaining agent in a workspace.")

    lead_agent = str(raw_data.get("lead_agent", ""))
    if lead_agent == agent_id:
        raise WorkspaceLoadError(
            f"Cannot delete lead agent '{agent_id}'. Assign a different lead agent first."
        )

    remaining = [item for item in agents if item.get("id") != agent_id]
    raw_data["agents"] = remaining
    updated = _write_and_validate(config_path, raw_data, root)

    prompt_rel = str(target.get("prompt_file", ""))
    still_referenced = any(str(item.get("prompt_file", "")) == prompt_rel for item in remaining)
    if prompt_rel and not still_referenced:
        try:
            prompt_path = resolve_confined_path(
                root,
                prompt_rel,
                field_name=f"agents.{agent_id}.prompt_file",
            )
            if prompt_path.is_file():
                prompt_path.unlink()
        except (WorkspaceLoadError, OSError):
            pass

    return updated


def update_workspace_settings(
    workspace_dir: Path | str,
    *,
    name: str | None = None,
    lead_agent: str | None = None,
    approval_on: list[str] | None = None,
    max_turns_per_task: int | None = None,
    max_hops_per_request: int | None = None,
    packet_char_budget: int | None = None,
    turn_timeout_seconds: int | None = None,
    tools_enabled: bool | None = None,
    tools_read_only: str | None = None,
    tools_file_write: str | None = None,
    tools_shell_exec: str | None = None,
    max_tool_steps_per_turn: int | None = None,
    command_timeout_seconds: int | None = None,
    active_rules: list[str] | None = None,
    active_skills: list[str] | None = None,
) -> WorkspaceConfig:
    """Update workspace metadata, lead agent, approval triggers, limits, and tool policy."""
    root, config_path, raw_data = _load_raw_workspace_yaml(workspace_dir)

    if name is not None:
        clean_name = name.strip()
        if not clean_name:
            raise WorkspaceLoadError("Workspace name must not be empty.")
        raw_data["name"] = clean_name

    if lead_agent is not None:
        clean_lead = lead_agent.strip()
        agent_ids = {str(item.get("id", "")) for item in _extract_agents_list(raw_data)}
        if clean_lead not in agent_ids:
            raise WorkspaceLoadError(f"lead_agent '{clean_lead}' does not match any defined agent.")
        raw_data["lead_agent"] = clean_lead

    if approval_on is not None:
        deduped: list[str] = []
        for trigger in approval_on:
            if trigger not in ALLOWED_APPROVAL_TRIGGERS:
                allowed = ", ".join(sorted(ALLOWED_APPROVAL_TRIGGERS))
                raise WorkspaceLoadError(
                    f"Invalid approval_on entry '{trigger}'. Allowed values: {allowed}."
                )
            if trigger not in deduped:
                deduped.append(trigger)
        raw_data["approval_on"] = deduped

    raw_limits = raw_data.get("limits")
    limits_dict: dict[str, object] = {}
    if isinstance(raw_limits, dict):
        for key, val in cast(dict[object, object], raw_limits).items():
            if isinstance(key, str):
                limits_dict[key] = val

    if max_turns_per_task is not None:
        limits_dict["max_turns_per_task"] = max_turns_per_task
    if max_hops_per_request is not None:
        limits_dict["max_hops_per_request"] = max_hops_per_request
    if packet_char_budget is not None:
        limits_dict["packet_char_budget"] = packet_char_budget
    if turn_timeout_seconds is not None:
        limits_dict["turn_timeout_seconds"] = turn_timeout_seconds

    if limits_dict:
        raw_data["limits"] = limits_dict

    raw_tools = raw_data.get("tools")
    tools_dict: dict[str, object] = {}
    if isinstance(raw_tools, dict):
        for key, val in cast(dict[object, object], raw_tools).items():
            if isinstance(key, str):
                tools_dict[key] = val

    if tools_enabled is not None:
        tools_dict["enabled"] = tools_enabled
    if tools_read_only is not None:
        tools_dict["read_only"] = tools_read_only
    if tools_file_write is not None:
        tools_dict["file_write"] = tools_file_write
    if tools_shell_exec is not None:
        tools_dict["shell_exec"] = tools_shell_exec
    if max_tool_steps_per_turn is not None:
        tools_dict["max_tool_steps_per_turn"] = max_tool_steps_per_turn
    if command_timeout_seconds is not None:
        tools_dict["command_timeout_seconds"] = command_timeout_seconds

    if tools_dict:
        raw_data["tools"] = tools_dict

    if active_rules is not None:
        raw_data["active_rules"] = list(dict.fromkeys(r.strip() for r in active_rules if r.strip()))
    if active_skills is not None:
        raw_data["active_skills"] = list(
            dict.fromkeys(s.strip() for s in active_skills if s.strip())
        )

    return _write_and_validate(config_path, raw_data, root)
