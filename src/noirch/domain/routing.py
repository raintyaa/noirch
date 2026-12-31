"""Deterministic routing for human messages and structured agent actions."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from noirch.domain.models import AgentAction
from noirch.domain.output import AgentOutput

_LEADING_MENTION_RE = re.compile(r"^\s*@([A-Za-z0-9_-]+)(?:[:,\s]+(.*))?$", re.DOTALL)


@dataclass(frozen=True)
class HumanRouteResult:
    """Routing outcome for a human message entering a shared channel."""

    target_agent_id: str
    cleaned_content: str
    reason: Literal["mention", "active_task_owner", "lead_fallback"]


@dataclass(frozen=True)
class AgentRouteDecision:
    """Routing outcome derived strictly from an agent's JSON action/target."""

    kind: Literal[
        "assign_subtask", "reply_to_parent", "transfer_owner", "propose_final", "ask_human"
    ]
    target_agent_id: str | None


def route_human_message(
    content: str,
    *,
    valid_agent_ids: set[str],
    lead_agent_id: str,
    active_task_owner_id: str | None = None,
) -> HumanRouteResult:
    """Route a human message deterministically without invoking an LLM."""
    if lead_agent_id not in valid_agent_ids:
        raise ValueError(f"lead_agent_id '{lead_agent_id}' is not in valid_agent_ids.")

    lower_to_canonical = {agent_id.lower(): agent_id for agent_id in valid_agent_ids}
    match = _LEADING_MENTION_RE.match(content)
    if match is not None:
        mentioned = lower_to_canonical.get(match.group(1).lower())
        if mentioned is not None:
            remainder = (match.group(2) or "").strip()
            cleaned = remainder if remainder else content.strip()
            return HumanRouteResult(
                target_agent_id=mentioned,
                cleaned_content=cleaned,
                reason="mention",
            )

    if active_task_owner_id is not None and active_task_owner_id in valid_agent_ids:
        return HumanRouteResult(
            target_agent_id=active_task_owner_id,
            cleaned_content=content.strip(),
            reason="active_task_owner",
        )

    return HumanRouteResult(
        target_agent_id=lead_agent_id,
        cleaned_content=content.strip(),
        reason="lead_fallback",
    )


def route_agent_action(
    output: AgentOutput,
    *,
    sender_id: str,
    task_owner_id: str,
    parent_owner_id: str | None,
    valid_agent_ids: set[str],
) -> AgentRouteDecision:
    """Route an agent's structured output strictly by `action` and `target`.

    Free-text `@mention` tokens inside `output.reply` are intentionally ignored.
    """
    if output.action is AgentAction.ASK_HUMAN:
        return AgentRouteDecision(kind="ask_human", target_agent_id=None)

    if output.action is AgentAction.ASSIGN:
        target = _require_peer_target(output.target, sender_id=sender_id, valid=valid_agent_ids)
        return AgentRouteDecision(kind="assign_subtask", target_agent_id=target)

    if output.action is AgentAction.TRANSFER:
        target = _require_peer_target(output.target, sender_id=sender_id, valid=valid_agent_ids)
        return AgentRouteDecision(kind="transfer_owner", target_agent_id=target)

    if output.action is AgentAction.REPLY:
        if parent_owner_id is None:
            raise ValueError("Cannot use action 'reply' on a root task with no parent owner.")
        return AgentRouteDecision(kind="reply_to_parent", target_agent_id=parent_owner_id)

    # AgentAction.FINAL: only the root task owner may propose closing the root task.
    if sender_id == task_owner_id and parent_owner_id is None:
        return AgentRouteDecision(kind="propose_final", target_agent_id=None)
    if parent_owner_id is not None:
        return AgentRouteDecision(kind="reply_to_parent", target_agent_id=parent_owner_id)
    raise ValueError(f"Agent '{sender_id}' cannot finalize task owned by '{task_owner_id}'.")


def _require_peer_target(
    target: str | None,
    *,
    sender_id: str,
    valid: set[str],
) -> str:
    if target is None:
        raise ValueError("A non-null target agent ID is required for this action.")
    if target == sender_id:
        raise ValueError(f"Agent '{sender_id}' cannot route an action to itself.")
    if target not in valid:
        raise ValueError(f"Unknown target agent '{target}'.")
    return target
