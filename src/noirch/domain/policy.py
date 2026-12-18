"""Orchestrator-enforced approval gate policy (never agent self-reported)."""

from __future__ import annotations

from dataclasses import dataclass

from noirch.domain.guards import LimitCheckResult
from noirch.domain.models import AgentAction, ApprovalActionKind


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
