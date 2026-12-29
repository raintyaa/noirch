"""Modular workspace loading, scaffolding, registry, and output isolation utilities."""

from noirch.workspace.editor import (
    AgentDetail,
    delete_agent,
    get_agent_detail,
    save_agent,
    update_agent_partial,
    update_workspace_settings,
)
from noirch.workspace.isolation import (
    IsolationError,
    task_output_dir,
    validate_artifact_filename,
    validate_task_id,
    write_approved_artifacts,
)
from noirch.workspace.loader import (
    ALLOWED_APPROVAL_TRIGGERS,
    FORBIDDEN_AGENT_KEYS,
    FORBIDDEN_TOP_LEVEL_KEYS,
    MAX_PROMPT_CHARS,
    WorkspaceConfig,
    WorkspaceLoadError,
    find_workspace_config_path,
    load_workspace,
    resolve_confined_path,
)
from noirch.workspace.manager import (
    WorkspaceInspection,
    WorkspaceLayout,
    WorkspaceTemplate,
    init_workspace,
    inspect_workspace_dir,
)
from noirch.workspace.recent import (
    MAX_RECENT_WORKSPACES,
    RecentWorkspaceEntry,
    RecentWorkspacesStore,
    default_recent_store_path,
)

__all__ = [
    "ALLOWED_APPROVAL_TRIGGERS",
    "FORBIDDEN_AGENT_KEYS",
    "FORBIDDEN_TOP_LEVEL_KEYS",
    "MAX_PROMPT_CHARS",
    "MAX_RECENT_WORKSPACES",
    "AgentDetail",
    "IsolationError",
    "RecentWorkspaceEntry",
    "RecentWorkspacesStore",
    "WorkspaceConfig",
    "WorkspaceInspection",
    "WorkspaceLayout",
    "WorkspaceLoadError",
    "WorkspaceTemplate",
    "default_recent_store_path",
    "delete_agent",
    "find_workspace_config_path",
    "get_agent_detail",
    "init_workspace",
    "inspect_workspace_dir",
    "load_workspace",
    "resolve_confined_path",
    "save_agent",
    "task_output_dir",
    "update_agent_partial",
    "update_workspace_settings",
    "validate_artifact_filename",
    "validate_task_id",
    "write_approved_artifacts",
]
