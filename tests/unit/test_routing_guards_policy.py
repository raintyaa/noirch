"""Unit tests for deterministic routing, turn/hop guards, and approval policy."""

from __future__ import annotations

import pytest

from noirch.domain.guards import check_limits
from noirch.domain.models import AgentAction, ApprovalActionKind, WorkspaceLimits
from noirch.domain.output import AgentOutput
from noirch.domain.policy import evaluate_approval_gate
from noirch.domain.routing import route_agent_action, route_human_message

VALID_AGENTS = {"strategist", "critic", "writer"}


def test_human_routing_mention_case_insensitive_and_punctuation() -> None:
    res1 = route_human_message(
        "@critic please review this plan",
        valid_agent_ids=VALID_AGENTS,
        lead_agent_id="strategist",
    )
    assert res1.target_agent_id == "critic"
    assert res1.cleaned_content == "please review this plan"
    assert res1.reason == "mention"

    res2 = route_human_message(
        "@CRITIC: check edge cases",
        valid_agent_ids=VALID_AGENTS,
        lead_agent_id="strategist",
    )
    assert res2.target_agent_id == "critic"
    assert res2.cleaned_content == "check edge cases"
    assert res2.reason == "mention"


def test_human_routing_unknown_mention_active_owner_and_lead_fallback() -> None:
    res_active = route_human_message(
        "@nobody look at this",
        valid_agent_ids=VALID_AGENTS,
        lead_agent_id="strategist",
        active_task_owner_id="writer",
    )
    assert res_active.target_agent_id == "writer"
    assert res_active.reason == "active_task_owner"

    res_lead = route_human_message(
        "Draft a brief outline",
        valid_agent_ids=VALID_AGENTS,
        lead_agent_id="strategist",
    )
    assert res_lead.target_agent_id == "strategist"
    assert res_lead.reason == "lead_fallback"

    with pytest.raises(ValueError, match="lead_agent_id"):
        route_human_message(
            "Hello",
            valid_agent_ids=VALID_AGENTS,
            lead_agent_id="unknown",
        )


def test_agent_routing_ignores_free_text_mentions() -> None:
    output = AgentOutput(
        reply="Hey @writer I think this is fine; handing to critic.",
        action=AgentAction.ASSIGN,
        target="critic",
    )
    decision = route_agent_action(
        output,
        sender_id="strategist",
        task_owner_id="strategist",
        parent_owner_id=None,
        valid_agent_ids=VALID_AGENTS,
    )
    assert decision.kind == "assign_subtask"
    assert decision.target_agent_id == "critic"


def test_agent_routing_transfer_reply_and_final() -> None:
    transfer = AgentOutput(reply="Take over.", action=AgentAction.TRANSFER, target="writer")
    assert (
        route_agent_action(
            transfer,
            sender_id="strategist",
            task_owner_id="strategist",
            parent_owner_id=None,
            valid_agent_ids=VALID_AGENTS,
        ).kind
        == "transfer_owner"
    )

    reply = AgentOutput(reply="Done reviewing.", action=AgentAction.REPLY)
    res_reply = route_agent_action(
        reply,
        sender_id="critic",
        task_owner_id="critic",
        parent_owner_id="strategist",
        valid_agent_ids=VALID_AGENTS,
    )
    assert res_reply.kind == "reply_to_parent"
    assert res_reply.target_agent_id == "strategist"

    with pytest.raises(ValueError, match="no parent owner"):
        route_agent_action(
            reply,
            sender_id="strategist",
            task_owner_id="strategist",
            parent_owner_id=None,
            valid_agent_ids=VALID_AGENTS,
        )

    final = AgentOutput(reply="Complete.", action=AgentAction.FINAL)
    assert (
        route_agent_action(
            final,
            sender_id="strategist",
            task_owner_id="strategist",
            parent_owner_id=None,
            valid_agent_ids=VALID_AGENTS,
        ).kind
        == "propose_final"
    )

    # A subtask agent emitting `final` cannot close the root task; route back to parent.
    subtask_final = route_agent_action(
        final,
        sender_id="critic",
        task_owner_id="critic",
        parent_owner_id="strategist",
        valid_agent_ids=VALID_AGENTS,
    )
    assert subtask_final.kind == "reply_to_parent"
    assert subtask_final.target_agent_id == "strategist"


def test_guards_check_turn_and_hop_limits() -> None:
    limits = WorkspaceLimits(max_turns_per_task=4, max_hops_per_request=2)

    ok = check_limits(turn_count=3, hop_count=1, limits=limits)
    assert not ok.exceeded
    assert ok.reason is None

    turn_hit = check_limits(turn_count=4, hop_count=0, limits=limits)
    assert turn_hit.exceeded
    assert turn_hit.reason is not None and "max_turns_per_task" in turn_hit.reason

    hop_hit = check_limits(turn_count=1, hop_count=2, limits=limits)
    assert hop_hit.exceeded
    assert hop_hit.reason is not None and "max_hops_per_request" in hop_hit.reason


def test_approval_policy_enforces_gates_deterministically() -> None:
    limits = WorkspaceLimits(max_turns_per_task=2, max_hops_per_request=2)
    not_exceeded = check_limits(turn_count=1, hop_count=0, limits=limits)
    exceeded = check_limits(turn_count=2, hop_count=0, limits=limits)

    # limit_reached is ALWAYS gated, even if approval_on is empty.
    limit_gate = evaluate_approval_gate(
        action=AgentAction.REPLY,
        approval_on=set(),
        limit_check=exceeded,
    )
    assert limit_gate.requires_approval
    assert limit_gate.action_kind is ApprovalActionKind.LIMIT_REACHED

    # finalize gate when enabled.
    finalize_gate = evaluate_approval_gate(
        action=AgentAction.FINAL,
        approval_on={"finalize"},
        limit_check=not_exceeded,
    )
    assert finalize_gate.requires_approval
    assert finalize_gate.action_kind is ApprovalActionKind.FINALIZE

    # handoff gate only when configured.
    no_handoff = evaluate_approval_gate(
        action=AgentAction.ASSIGN,
        approval_on={"finalize"},
        limit_check=not_exceeded,
    )
    assert not no_handoff.requires_approval

    handoff_assign = evaluate_approval_gate(
        action=AgentAction.ASSIGN,
        approval_on={"handoff"},
        limit_check=not_exceeded,
    )
    assert handoff_assign.requires_approval
    assert handoff_assign.action_kind is ApprovalActionKind.HANDOFF

    handoff_transfer = evaluate_approval_gate(
        action=AgentAction.TRANSFER,
        approval_on={"handoff"},
        limit_check=not_exceeded,
    )
    assert handoff_transfer.requires_approval
    assert handoff_transfer.action_kind is ApprovalActionKind.HANDOFF

    # reply does not trigger a gate when within limits.
    reply_gate = evaluate_approval_gate(
        action=AgentAction.REPLY,
        approval_on={"finalize", "handoff"},
        limit_check=not_exceeded,
    )
    assert not reply_gate.requires_approval
