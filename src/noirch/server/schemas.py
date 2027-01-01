"""Pydantic v2 request and response schemas for the Noirch local HTTP API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from noirch.runtime.loop import ApprovalChoice


class HealthResponse(BaseModel):
    status: str
    version: str
    workspace: str


class AgentSummary(BaseModel):
    id: str
    name: str
    role: str
    model: str
    temperature: float | None = None


class ToolPermissionsSchema(BaseModel):
    enabled: bool = True
    read_only: Literal["auto", "ask", "deny"] = "auto"
    file_write: Literal["auto", "ask", "deny"] = "ask"
    shell_exec: Literal["auto", "ask", "deny"] = "ask"
    max_tool_steps_per_turn: int = 12
    command_timeout_seconds: int = 60


class WorkspaceResponse(BaseModel):
    name: str
    root_dir: str
    lead_agent_id: str
    approval_on: list[str]
    max_turns_per_task: int
    max_hops_per_request: int
    packet_char_budget: int
    turn_timeout_seconds: int
    agents: list[AgentSummary]
    tools: ToolPermissionsSchema = Field(default_factory=ToolPermissionsSchema)
    is_git_repo: bool = False
    git_branch: str | None = None
    is_scratch: bool = False
    outputs_dir: str = ""
    active_rules: list[str] = Field(default_factory=list)
    active_skills: list[str] = Field(default_factory=list)


class ModelCheckResponse(BaseModel):
    ok: bool
    missing_models: list[str]
    error: str | None = None


class ModelCatalogResponse(BaseModel):
    models: list[str]
    error: str | None = None


class AgentDetailResponse(BaseModel):
    id: str
    name: str
    role: str
    model: str
    prompt_file: str
    system_prompt: str
    temperature: float | None = None


class RolePresetResponse(BaseModel):
    id: str
    name: str
    category: str
    role: str
    summary: str
    system_prompt: str


class CreateAgentRequest(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    role: str = Field(min_length=1)
    model: str = Field(min_length=1)
    system_prompt: str = Field(default="")
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)


class UpdateAgentRequest(BaseModel):
    name: str | None = None
    role: str | None = None
    model: str | None = None
    system_prompt: str | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)


class UpdateWorkspaceSettingsRequest(BaseModel):
    name: str | None = None
    lead_agent_id: str | None = None
    approval_on: list[str] | None = None
    max_turns_per_task: int | None = Field(default=None, gt=0)
    max_hops_per_request: int | None = Field(default=None, gt=0)
    packet_char_budget: int | None = Field(default=None, ge=1000)
    turn_timeout_seconds: int | None = Field(default=None, gt=0)
    tools_enabled: bool | None = None
    tools_read_only: Literal["auto", "ask", "deny"] | None = None
    tools_file_write: Literal["auto", "ask", "deny"] | None = None
    tools_shell_exec: Literal["auto", "ask", "deny"] | None = None
    max_tool_steps_per_turn: int | None = Field(default=None, ge=1, le=50)
    command_timeout_seconds: int | None = Field(default=None, ge=5, le=600)
    active_rules: list[str] | None = None
    active_skills: list[str] | None = None


class CreateTaskRequest(BaseModel):
    request: str = Field(default="")
    model_override: str | None = None
    channel_id: str | None = None
    active_rules: list[str] | None = None
    active_skills: list[str] | None = None
    attachments: list[str] | None = None


class UploadImageRequest(BaseModel):
    filename: str = Field(min_length=1)
    media_type: str = Field(min_length=1)
    data_base64: str = Field(min_length=1)


class UploadedImageResponse(BaseModel):
    id: str
    path: str
    filename: str
    media_type: str
    width: int
    height: int
    size_bytes: int


class CreateTaskResponse(BaseModel):
    channel_id: str
    root_task_id: str
    status: str


class ResumeTaskResponse(BaseModel):
    channel_id: str
    root_task_id: str
    task_id: str
    status: str


class CancelTaskResponse(BaseModel):
    cancelled_task_ids: list[str]


class ChannelSummary(BaseModel):
    id: str
    workspace_name: str
    lead_agent_id: str
    status: str
    created_at: str
    task_count: int
    pending_approvals: int
    root_status: str | None = None
    title: str | None = None


class DeleteChannelResponse(BaseModel):
    channel_id: str
    deleted: bool


class TaskResponse(BaseModel):
    id: str
    channel_id: str
    parent_task_id: str | None = None
    owner_agent_id: str
    status: str
    turn_count: int
    hop_count: int
    attempts: int
    last_error: str | None = None
    created_at: str
    updated_at: str
    model_override: str | None = None


class MessageResponse(BaseModel):
    id: str
    channel_id: str
    task_id: str | None = None
    author_kind: str
    author_id: str
    author_label: str
    content: str
    created_at: str


class ApprovalResponse(BaseModel):
    id: str
    task_id: str
    agent_id: str
    action_kind: str
    summary: str
    payload: dict[str, object]
    status: str
    feedback: str | None = None
    created_at: str
    resolved_at: str | None = None


class RespondApprovalRequest(BaseModel):
    choice: ApprovalChoice
    feedback: str | None = None
    extra_turns: int = Field(default=4, ge=1, le=50)


class RespondApprovalResponse(BaseModel):
    approval_id: str
    accepted: bool


class ArtifactSummary(BaseModel):
    name: str
    size_bytes: int


class ArtifactContentResponse(BaseModel):
    name: str
    content: str


class RecentWorkspaceResponse(BaseModel):
    name: str
    path: str
    last_opened_at: str
    exists: bool


class InspectWorkspaceRequest(BaseModel):
    path: str = Field(min_length=1)


class InspectWorkspaceResponse(BaseModel):
    path: str
    exists: bool
    is_dir: bool
    has_workspace: bool
    workspace_name: str | None = None
    error: str | None = None


class OpenWorkspaceRequest(BaseModel):
    path: str = Field(min_length=1)


class InitWorkspaceRequest(BaseModel):
    path: str = Field(min_length=1)
    name: str | None = None
    template: Literal["coding", "general"] = "coding"
    layout: Literal["hidden", "root"] = "hidden"
    create_dir: bool = True


class ProjectFileEntryResponse(BaseModel):
    name: str
    path: str
    kind: str
    size_bytes: int


class ProjectFilesResponse(BaseModel):
    path: str
    entries: list[ProjectFileEntryResponse]


class ProjectFileContentResponse(BaseModel):
    path: str
    content: str
    truncated: bool = False


class GitStatusResponse(BaseModel):
    ok: bool
    status: str
    diff: str | None = None


class EventEnvelopeResponse(BaseModel):
    seq: int
    event_id: str
    type: str
    channel_id: str
    task_id: str | None = None
    timestamp: str
    payload: dict[str, object]


class LibraryItemResponse(BaseModel):
    id: str
    name: str
    kind: Literal["rule", "skill"]
    category: str
    description: str
    char_count: int
    est_tokens: int
    source: Literal["builtin", "library", "workspace"]


class WorkspaceLibraryResponse(BaseModel):
    library_root: str
    active_rules: list[str]
    active_skills: list[str]
    rules: list[LibraryItemResponse]
    skills: list[LibraryItemResponse]


class SyncLibraryResponse(BaseModel):
    rules_synced: int
    skills_synced: int
    library_root: str


class ModelUsageSummary(BaseModel):
    model: str
    turns: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated: bool


class ChannelUsageResponse(BaseModel):
    channel_id: str
    total_turns: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    has_estimated: bool
    last_context_chars: int
    packet_char_budget: int
    models: list[ModelUsageSummary]
