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


class ModelCheckResponse(BaseModel):
    ok: bool
    missing_models: list[str]
    error: str | None = None


class CreateTaskRequest(BaseModel):
    request: str = Field(min_length=1)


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
