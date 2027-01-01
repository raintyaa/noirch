"""Pure domain models and enums for Noirch."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class TaskStatus(StrEnum):
    """Lifecycle states of a task in the Noirch orchestration store."""

    QUEUED = "queued"
    RUNNING = "running"
    WAITING_SUBTASK = "waiting_subtask"
    WAITING_APPROVAL = "waiting_approval"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class AuthorKind(StrEnum):
    """Sender categories for channel messages."""

    HUMAN = "human"
    AGENT = "agent"
    SYSTEM = "system"


class AgentAction(StrEnum):
    """Structured actions an agent may emit in its JSON output."""

    ASSIGN = "assign"
    REPLY = "reply"
    TRANSFER = "transfer"
    FINAL = "final"
    TOOL = "tool"
    ASK_HUMAN = "ask_human"


class ApprovalActionKind(StrEnum):
    """Gate categories enforced by the orchestrator."""

    FINALIZE = "finalize"
    HANDOFF = "handoff"
    LIMIT_REACHED = "limit_reached"
    TOOL_EXEC = "tool_exec"
    ASK_HUMAN = "ask_human"


class ToolCategory(StrEnum):
    """Risk classification for native coding harness tools."""

    READ_ONLY = "read_only"
    FILE_WRITE = "file_write"
    SHELL_EXEC = "shell_exec"


class ToolPermissionMode(StrEnum):
    """Orchestrator-enforced execution policy per tool category."""

    AUTO = "auto"
    ASK = "ask"
    DENY = "deny"


@dataclass(frozen=True)
class ToolPermissions:
    """Workspace-level permission matrix for the native coding harness."""

    enabled: bool = True
    read_only: ToolPermissionMode = ToolPermissionMode.AUTO
    file_write: ToolPermissionMode = ToolPermissionMode.ASK
    shell_exec: ToolPermissionMode = ToolPermissionMode.ASK
    max_tool_steps_per_turn: int = 12
    command_timeout_seconds: int = 60


class ApprovalStatus(StrEnum):
    """Resolution states of a human approval record."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class ChannelStatus(StrEnum):
    """Lifecycle states of a shared collaboration channel."""

    ACTIVE = "active"
    ARCHIVED = "archived"


@dataclass(frozen=True)
class WorkspaceLimits:
    """Guardrail limits governing task execution and context sizing."""

    max_turns_per_task: int = 8
    max_hops_per_request: int = 4
    packet_char_budget: int = 60_000
    turn_timeout_seconds: int = 120


@dataclass(frozen=True)
class AgentSpec:
    """Definition of a configured teammate inside a workspace."""

    id: str
    name: str
    role: str
    model: str
    system_prompt: str
    temperature: float | None = None


@dataclass(frozen=True)
class Channel:
    """One shared collaboration channel bound to a root request."""

    id: str
    workspace_name: str
    lead_agent_id: str
    status: ChannelStatus
    created_at: str


@dataclass(frozen=True)
class Task:
    """Single-owner unit of work tracked in the durable task tree."""

    id: str
    channel_id: str
    parent_task_id: str | None
    owner_agent_id: str
    status: TaskStatus
    turn_count: int
    hop_count: int
    attempts: int
    last_error: str | None
    isolation_path: str | None
    created_at: str
    updated_at: str
    model_override: str | None = None


@dataclass(frozen=True)
class Message:
    """Canonical channel transcript entry with explicit author attribution."""

    id: str
    channel_id: str
    task_id: str | None
    author_kind: AuthorKind
    author_id: str
    reply_to_id: str | None
    content: str
    command_id: str | None
    created_at: str


@dataclass(frozen=True)
class Approval:
    """Orchestrator-enforced human approval gate record."""

    id: str
    task_id: str
    agent_id: str
    action_kind: ApprovalActionKind
    summary: str
    payload_json: str
    status: ApprovalStatus
    feedback: str | None
    created_at: str
    resolved_at: str | None


@dataclass(frozen=True)
class EventRecord:
    """Append-only audit log entry indexed by monotonic sequence number."""

    seq: int
    event_id: str
    channel_id: str
    task_id: str | None
    type: str
    payload_json: str
    created_at: str


@dataclass(frozen=True)
class ArtifactProposal:
    """Proposed output file emitted by an agent before human approval."""

    name: str
    content: str


@dataclass(frozen=True)
class RuleDoc:
    """Intact rule or skill document injected verbatim into the system prompt."""

    id: str
    name: str
    content: str


@dataclass(frozen=True)
class SkillSummary:
    """Lightweight metadata entry advertised for on-demand `read_skill` access."""

    id: str
    name: str
    description: str


@dataclass(frozen=True)
class ImageAttachment:
    """Bounded image reference attached to a context packet for vision-capable models."""

    path: str
    media_type: str
    data_url: str
    width: int = 0
    height: int = 0
    label: str = ""


@dataclass(frozen=True)
class ContextPacket:
    """Bounded prompt package handed to a worker adapter for one turn."""

    channel_id: str
    task_id: str
    agent_id: str
    model: str
    system_prompt: str
    user_prompt: str
    char_count: int
    omitted_messages: int
    temperature: float | None = None
    images: tuple[ImageAttachment, ...] = ()
