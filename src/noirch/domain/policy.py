"""Orchestrator-enforced approval gate policy (never agent self-reported)."""

from __future__ import annotations

from dataclasses import dataclass

from noirch.domain.guards import LimitCheckResult
from noirch.domain.models import (
    AgentAction,
    ApprovalActionKind,
    ToolCategory,
    ToolPermissionMode,
    ToolPermissions,
)

TOOL_CATEGORIES: dict[str, ToolCategory] = {
    "list_dir": ToolCategory.READ_ONLY,
    "read_file": ToolCategory.READ_ONLY,
    "find_files": ToolCategory.READ_ONLY,
    "grep_search": ToolCategory.READ_ONLY,
    "git_status": ToolCategory.READ_ONLY,
    "git_diff": ToolCategory.READ_ONLY,
    "read_skill": ToolCategory.READ_ONLY,
    "view_image": ToolCategory.READ_ONLY,
    "write_file": ToolCategory.FILE_WRITE,
    "edit_file": ToolCategory.FILE_WRITE,
    "delete_file": ToolCategory.FILE_WRITE,
    "run_command": ToolCategory.SHELL_EXEC,
}


def evaluate_tool_permission(
    tool_name: str,
    permissions: ToolPermissions,
) -> ToolPermissionMode:
    """Resolve the orchestrator-enforced permission mode for a tool call."""
    if not permissions.enabled:
        return ToolPermissionMode.DENY
    category = TOOL_CATEGORIES.get(tool_name)
    if category is None:
        return ToolPermissionMode.DENY
    if category is ToolCategory.READ_ONLY:
        return permissions.read_only
    if category is ToolCategory.FILE_WRITE:
        return permissions.file_write
    return permissions.shell_exec


@dataclass(frozen=True)
class ApprovalGateDecision:
    """Deterministic decision stating whether execution must pause for a human."""

    requires_approval: bool
    action_kind: ApprovalActionKind | None
    reason: str | None


def evaluate_approval_gate(
    *,
    action: AgentAction | None,
    approval_on: set[str],
    limit_check: LimitCheckResult,
) -> ApprovalGateDecision:
    """Determine whether the orchestrator must stop at a human approval gate.

    `limit_reached` is unconditionally enforced regardless of `approval_on`.
    """
    if limit_check.exceeded:
        return ApprovalGateDecision(
            requires_approval=True,
            action_kind=ApprovalActionKind.LIMIT_REACHED,
            reason=limit_check.reason or "Task execution limit reached.",
        )

    if action is AgentAction.ASK_HUMAN:
        return ApprovalGateDecision(
            requires_approval=True,
            action_kind=ApprovalActionKind.ASK_HUMAN,
            reason="Agent requested human input before continuing.",
        )

    if action is AgentAction.FINAL and "finalize" in approval_on:
        return ApprovalGateDecision(
            requires_approval=True,
            action_kind=ApprovalActionKind.FINALIZE,
            reason="Final deliverable requires human approval before completion.",
        )

    if (
        action is not None
        and action in {AgentAction.ASSIGN, AgentAction.TRANSFER}
        and "handoff" in approval_on
    ):
        return ApprovalGateDecision(
            requires_approval=True,
            action_kind=ApprovalActionKind.HANDOFF,
            reason=f"Action '{action.value}' requires human approval before handoff.",
        )

    return ApprovalGateDecision(requires_approval=False, action_kind=None, reason=None)
