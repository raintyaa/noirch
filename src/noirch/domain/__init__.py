"""Pure functional domain core for Noirch.

This package must contain zero I/O (no filesystem, network, SQLite, or
ambient clock/randomness calls).
"""

from noirch.domain.guards import LimitCheckResult, check_limits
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
from noirch.domain.packets import build_context_packet, format_author_label
from noirch.domain.policy import ApprovalGateDecision, evaluate_approval_gate
from noirch.domain.routing import (
    AgentRouteDecision,
    HumanRouteResult,
    route_agent_action,
    route_human_message,
)

__all__ = [
    "AgentAction",
    "AgentOutput",
    "AgentOutputError",
    "AgentRouteDecision",
    "AgentSpec",
    "Approval",
    "ApprovalActionKind",
    "ApprovalGateDecision",
    "ApprovalStatus",
    "ArtifactOutput",
    "ArtifactProposal",
    "AuthorKind",
    "Channel",
    "ChannelStatus",
    "ContextPacket",
    "EventRecord",
    "HumanRouteResult",
    "LimitCheckResult",
    "Message",
    "Task",
    "TaskStatus",
    "WorkspaceLimits",
    "build_context_packet",
    "check_limits",
    "evaluate_approval_gate",
    "format_author_label",
    "parse_agent_output",
    "route_agent_action",
    "route_human_message",
]
