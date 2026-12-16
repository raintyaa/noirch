"""Unit tests for strict agent JSON output parsing and validation."""

from __future__ import annotations

import json

import pytest

from noirch.domain.models import AgentAction
from noirch.domain.output import AgentOutputError, parse_agent_output

VALID_AGENTS = {"strategist", "critic", "writer"}


def test_parse_valid_assign_action() -> None:
    raw = json.dumps(
        {
            "reply": "Please review this draft outline.",
            "action": "assign",
            "target": "critic",
        }
    )
    output = parse_agent_output(raw, sender_id="strategist", valid_agent_ids=VALID_AGENTS)
    assert output.action is AgentAction.ASSIGN
    assert output.target == "critic"
    assert output.artifacts == []


def test_parse_valid_transfer_action() -> None:
    raw = json.dumps(
        {
            "reply": "Handing ownership over to writer.",
            "action": "transfer",
            "target": "writer",
            "artifacts": [],
        }
    )
    output = parse_agent_output(raw, sender_id="strategist", valid_agent_ids=VALID_AGENTS)
    assert output.action is AgentAction.TRANSFER
    assert output.target == "writer"


def test_parse_valid_reply_with_and_without_target() -> None:
    raw_without = json.dumps({"reply": "Here is my critique.", "action": "reply"})
    out_without = parse_agent_output(raw_without, sender_id="critic", valid_agent_ids=VALID_AGENTS)
    assert out_without.action is AgentAction.REPLY
    assert out_without.target is None

    raw_with = json.dumps(
        {"reply": "Returning findings.", "action": "reply", "target": "strategist"}
    )
    out_with = parse_agent_output(raw_with, sender_id="critic", valid_agent_ids=VALID_AGENTS)
    assert out_with.target == "strategist"


def test_parse_valid_final_with_artifacts_and_code_fence() -> None:
    payload = json.dumps(
        {
            "reply": "Final plan is ready for approval.",
            "action": "final",
            "artifacts": [{"name": "plan.md", "content": "# Plan\nDetails"}],
        }
    )
    fenced = f"```json\n{payload}\n```"
    output = parse_agent_output(fenced, sender_id="strategist", valid_agent_ids=VALID_AGENTS)
    assert output.action is AgentAction.FINAL
    assert output.target is None
    assert len(output.artifacts) == 1
    assert output.artifacts[0].name == "plan.md"


def test_reject_invalid_json_and_non_object() -> None:
    with pytest.raises(AgentOutputError, match="Invalid JSON"):
        parse_agent_output("{not valid json", sender_id="strategist", valid_agent_ids=VALID_AGENTS)

    with pytest.raises(AgentOutputError, match="single JSON object"):
        parse_agent_output('["a", "b"]', sender_id="strategist", valid_agent_ids=VALID_AGENTS)


def test_reject_extra_keys_and_empty_reply() -> None:
    extra_key = json.dumps({"reply": "Hi", "action": "reply", "extra": 123})
    with pytest.raises(AgentOutputError, match="extra"):
        parse_agent_output(extra_key, sender_id="strategist", valid_agent_ids=VALID_AGENTS)

    empty_reply = json.dumps({"reply": "   ", "action": "reply"})
    with pytest.raises(AgentOutputError, match="reply"):
        parse_agent_output(empty_reply, sender_id="strategist", valid_agent_ids=VALID_AGENTS)


@pytest.mark.parametrize("action", ["assign", "transfer"])
def test_reject_missing_target_or_artifacts_on_handoff(action: str) -> None:
    missing_target = json.dumps({"reply": "Go", "action": action})
    with pytest.raises(AgentOutputError, match="target"):
        parse_agent_output(missing_target, sender_id="strategist", valid_agent_ids=VALID_AGENTS)

    with_artifacts = json.dumps(
        {
            "reply": "Go",
            "action": action,
            "target": "critic",
            "artifacts": [{"name": "a.md", "content": "x"}],
        }
    )
    with pytest.raises(AgentOutputError, match="artifacts"):
        parse_agent_output(with_artifacts, sender_id="strategist", valid_agent_ids=VALID_AGENTS)


def test_reject_self_target_unknown_target_and_target_on_final() -> None:
    self_target = json.dumps({"reply": "Self", "action": "assign", "target": "strategist"})
    with pytest.raises(AgentOutputError, match="cannot target itself"):
        parse_agent_output(self_target, sender_id="strategist", valid_agent_ids=VALID_AGENTS)

    unknown_target = json.dumps({"reply": "Who?", "action": "assign", "target": "ghost"})
    with pytest.raises(AgentOutputError, match="Unknown target"):
        parse_agent_output(unknown_target, sender_id="strategist", valid_agent_ids=VALID_AGENTS)

    final_with_target = json.dumps(
        {"reply": "Done", "action": "final", "target": "critic", "artifacts": []}
    )
    with pytest.raises(AgentOutputError, match="null/omitted"):
        parse_agent_output(final_with_target, sender_id="strategist", valid_agent_ids=VALID_AGENTS)


@pytest.mark.parametrize(
    "bad_name",
    [
        "",
        "   ",
        " lead.md",
        "../secret.md",
        "sub/file.md",
        "sub\\file.md",
        "a..b.md",
        ".",
        "..",
        "C:evil.txt",
        "bad\x00name.md",
    ],
)
def test_reject_unsafe_artifact_names(bad_name: str) -> None:
    raw = json.dumps(
        {
            "reply": "Done",
            "action": "final",
            "artifacts": [{"name": bad_name, "content": "data"}],
        }
    )
    with pytest.raises(AgentOutputError, match="Artifact name"):
        parse_agent_output(raw, sender_id="strategist", valid_agent_ids=VALID_AGENTS)
