"""Unit tests for the bounded context packet builder."""

from __future__ import annotations

from noirch.domain.models import (
    AgentSpec,
    AuthorKind,
    Channel,
    ChannelStatus,
    Message,
    Task,
    TaskStatus,
    WorkspaceLimits,
)
from noirch.domain.packets import build_context_packet, format_author_label


def _sample_channel() -> Channel:
    return Channel(
        id="ch-1",
        workspace_name="demo",
        lead_agent_id="strategist",
        status=ChannelStatus.ACTIVE,
        created_at="2026-12-19T10:00:00+00:00",
    )


def _sample_task() -> Task:
    return Task(
        id="task-1",
        channel_id="ch-1",
        parent_task_id=None,
        owner_agent_id="strategist",
        status=TaskStatus.RUNNING,
        turn_count=2,
        hop_count=1,
        attempts=0,
        last_error=None,
        isolation_path=None,
        created_at="2026-12-19T10:00:00+00:00",
        updated_at="2026-12-19T10:00:00+00:00",
    )


def _sample_agents() -> tuple[AgentSpec, AgentSpec]:
    strategist = AgentSpec(
        id="strategist",
        name="Strategist",
        role="Plans deliverables",
        model="ag/gemini-4-argon-high",
        system_prompt="You design clear plans.",
    )
    critic = AgentSpec(
        id="critic",
        name="Critic",
        role="Reviews drafts for flaws",
        model="ag/claude-sonnet-5-5",
        system_prompt="You critique drafts constructively.",
    )
    return strategist, critic


def _msg(idx: int, kind: AuthorKind, author_id: str, content: str) -> Message:
    return Message(
        id=f"m-{idx}",
        channel_id="ch-1",
        task_id="task-1",
        author_kind=kind,
        author_id=author_id,
        reply_to_id=None,
        content=content,
        command_id=None,
        created_at=f"2026-12-19T10:00:0{idx % 10}+00:00",
    )


def test_author_labels_are_strictly_attributed() -> None:
    names = {"strategist": "Strategist", "critic": "Critic"}
    assert format_author_label(_msg(1, AuthorKind.HUMAN, "user", "hi"), names) == "[Human]"
    assert (
        format_author_label(_msg(2, AuthorKind.AGENT, "critic", "note"), names)
        == "[Teammate Critic]"
    )
    assert format_author_label(_msg(3, AuthorKind.SYSTEM, "sys", "info"), names) == "[System]"


def test_packet_includes_roster_contract_and_repair_feedback() -> None:
    strategist, critic = _sample_agents()
    messages = [
        _msg(1, AuthorKind.HUMAN, "user", "Plan a release checklist."),
        _msg(2, AuthorKind.AGENT, "critic", "Check rollback steps."),
        _msg(3, AuthorKind.SYSTEM, "sys", "Turn resumed."),
    ]
    packet = build_context_packet(
        channel=_sample_channel(),
        task=_sample_task(),
        agent=strategist,
        teammates=[strategist, critic],
        messages=messages,
        limits=WorkspaceLimits(packet_char_budget=5000),
        repair_feedback="Missing required 'target' field.",
    )
    assert "critic (Critic): Reviews drafts for flaws" in packet.system_prompt
    assert (
        '"action": "assign" | "reply" | "transfer" | "ask_human" | "final"' in packet.system_prompt
    )
    assert "[Human] Plan a release checklist." in packet.user_prompt
    assert "[Teammate Critic] Check rollback steps." in packet.user_prompt
    assert "[System] Turn resumed." in packet.user_prompt
    assert "Repair required" in packet.user_prompt
    assert "Missing required 'target' field." in packet.user_prompt
    assert "Context budget: 5,000 chars" in packet.user_prompt
    assert packet.temperature is None
    assert packet.omitted_messages == 0
    assert packet.char_count == len(packet.system_prompt) + len(packet.user_prompt)


def test_packet_budget_drops_oldest_messages_first() -> None:
    strategist, critic = _sample_agents()
    # First get overhead with zero messages so we can pick a tight deterministic budget.
    base = build_context_packet(
        channel=_sample_channel(),
        task=_sample_task(),
        agent=strategist,
        teammates=[strategist, critic],
        messages=[],
        limits=WorkspaceLimits(packet_char_budget=10_000),
    )
    budget = base.char_count + 240
    messages = [_msg(i, AuthorKind.HUMAN, "user", f"msg-{i} " + ("x" * 70)) for i in range(6)]
    packet = build_context_packet(
        channel=_sample_channel(),
        task=_sample_task(),
        agent=strategist,
        teammates=[strategist, critic],
        messages=messages,
        limits=WorkspaceLimits(packet_char_budget=budget),
    )
    assert packet.char_count <= budget
    assert packet.omitted_messages > 0
    assert "earlier messages omitted due to context budget" in packet.user_prompt
    assert "msg-5" in packet.user_prompt
    assert "msg-0" not in packet.user_prompt


def test_packet_truncates_oversized_single_newest_message() -> None:
    strategist, critic = _sample_agents()
    base = build_context_packet(
        channel=_sample_channel(),
        task=_sample_task(),
        agent=strategist,
        teammates=[strategist, critic],
        messages=[],
        limits=WorkspaceLimits(packet_char_budget=10_000),
    )
    budget = base.char_count + 120
    messages = [_msg(1, AuthorKind.HUMAN, "user", "A" * 500)]
    packet = build_context_packet(
        channel=_sample_channel(),
        task=_sample_task(),
        agent=strategist,
        teammates=[strategist, critic],
        messages=messages,
        limits=WorkspaceLimits(packet_char_budget=budget),
    )
    assert packet.char_count <= budget
    assert "[truncated]" in packet.user_prompt
