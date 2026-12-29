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
    ToolCategory,
    ToolPermissionMode,
    ToolPermissions,
    WorkspaceLimits,
)
from noirch.domain.output import (
    KNOWN_TOOL_NAMES,
    MAX_TOOL_CALLS_PER_STEP,
    AgentOutput,
    AgentOutputError,
    ArtifactOutput,
    ToolCallOutput,
    parse_agent_output,
)
from noirch.domain.packets import build_context_packet, format_author_label
from noirch.domain.policy import (
    TOOL_CATEGORIES,
    ApprovalGateDecision,
    evaluate_approval_gate,
    evaluate_tool_permission,
)
from noirch.domain.routing import (
    AgentRouteDecision,
    HumanRouteResult,
    route_agent_action,
    route_human_message,
)

__all__ = [
    "KNOWN_TOOL_NAMES",
    "MAX_TOOL_CALLS_PER_STEP",
    "TOOL_CATEGORIES",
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
    "ToolCallOutput",
    "ToolCategory",
    "ToolPermissionMode",
    "ToolPermissions",
    "WorkspaceLimits",
    "build_context_packet",
    "check_limits",
    "evaluate_approval_gate",
    "evaluate_tool_permission",
    "format_author_label",
    "parse_agent_output",
    "route_agent_action",
    "route_human_message",
]
