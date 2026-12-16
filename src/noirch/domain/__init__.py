"""Pure functional domain core for Noirch.

This package must contain zero I/O (no filesystem, network, SQLite, or
ambient clock/randomness calls).
"""

from noirch.domain.models import (
    AgentAction,
    AgentSpec,
    Approval,
    ApprovalActionKind,
    ApprovalStatus,
    ArtifactProposal,
    AuthorKind,
    Channel,
    ChannelStatus,
    ContextPacket,
    EventRecord,
    Message,
    Task,
    TaskStatus,
    WorkspaceLimits,
)
from noirch.domain.output import (
    AgentOutput,
    AgentOutputError,
    ArtifactOutput,
    parse_agent_output,
)

__all__ = [
    "AgentAction",
    "AgentOutput",
    "AgentOutputError",
    "AgentSpec",
    "Approval",
    "ApprovalActionKind",
    "ApprovalStatus",
    "ArtifactOutput",
    "ArtifactProposal",
    "AuthorKind",
    "Channel",
    "ChannelStatus",
    "ContextPacket",
    "EventRecord",
    "Message",
    "Task",
    "TaskStatus",
    "WorkspaceLimits",
    "parse_agent_output",
]
