"""Integration tests for all 6 noirch CLI commands."""

from __future__ import annotations

import io
import json
from pathlib import Path

from noirch.adapters.base import AdapterErrorKind, TurnError, TurnResult
from noirch.adapters.fake import FakeWorkerAdapter
from noirch.cli import main
from noirch.config import HostConfig
from noirch.workspace.loader import WorkspaceConfig


def _create_workspace(ws: Path) -> None:
    (ws / "agents").mkdir(parents=True, exist_ok=True)
    (ws / "agents" / "s.md").write_text("Design clear plans.", encoding="utf-8")
    (ws / "agents" / "c.md").write_text("Review drafts sharply.", encoding="utf-8")
    (ws / "workspace.yaml").write_text(
        """
version: 1
name: cli-demo
lead_agent: strategist
approval_on:
  - finalize
limits:
  max_turns_per_task: 8
  max_hops_per_request: 4
  packet_char_budget: 60000
  turn_timeout_seconds: 60
agents:
  - id: strategist
    name: Strategist
    role: Plans deliverables
    prompt_file: agents/s.md
    model: ag/gemini-4-argon-high
  - id: critic
    name: Critic
    role: Reviews drafts
    prompt_file: agents/c.md
    model: ag/claude-sonnet-5-5
""".lstrip(),
        encoding="utf-8",
    )


def _extract_value(text: str, prefix: str) -> str:
    for line in text.splitlines():
        if line.startswith(prefix):
            return line.removeprefix(prefix).strip()
    raise AssertionError(f"Could not find line starting with {prefix!r} in:\n{text}")


def test_cli_check_valid_missing_and_skip(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    _create_workspace(ws)

    out_ok = io.StringIO()
    err_ok = io.StringIO()
    code_ok = main(
        ["check", str(ws)],
        environ={},
        adapter_factory=lambda _h, _w: FakeWorkerAdapter(
            available_models={"ag/gemini-4-argon-high", "ag/claude-sonnet-5-5"}
        ),
        stdout=out_ok,
        stderr=err_ok,
    )
    assert code_ok == 0
    assert "OK:" in out_ok.getvalue()
    assert "models=validated" in out_ok.getvalue()

    out_bad = io.StringIO()
    err_bad = io.StringIO()
    code_bad = main(
        ["check", str(ws)],
        environ={},
        adapter_factory=lambda _h, _w: FakeWorkerAdapter(
            available_models={"ag/gemini-4-argon-high"}
        ),
        stdout=out_bad,
        stderr=err_bad,
    )
    assert code_bad == 1
    assert "ag/claude-sonnet-5-5" in err_bad.getvalue()

    out_skip = io.StringIO()
    code_skip = main(
        ["check", str(ws), "--skip-model-check"],
        environ={},
        adapter_factory=lambda _h, _w: FakeWorkerAdapter(available_models=set()),
        stdout=out_skip,
        stderr=io.StringIO(),
    )
    assert code_skip == 0
    assert "models=skipped" in out_skip.getvalue()


def test_cli_run_reject_feedback_approve_status_and_transcript(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    _create_workspace(ws)
    adapter = FakeWorkerAdapter(
        responses=[
            json.dumps(
                {
                    "reply": "Initial draft ready.",
                    "action": "final",
                    "artifacts": [{"name": "plan.md", "content": "draft v1"}],
                }
            ),
            json.dumps(
                {
                    "reply": "Updated draft with security notes.",
                    "action": "final",
                    "artifacts": [{"name": "plan.md", "content": "draft v2 security"}],
                }
            ),
        ]
    )
    answers = iter(["r", "Add security notes.", "a"])
    out = io.StringIO()
    err = io.StringIO()

    def factory(_h: HostConfig, _w: WorkspaceConfig) -> FakeWorkerAdapter:
        return adapter

    code = main(
        ["run", str(ws), "Draft deployment plan", "--skip-model-check"],
        environ={},
        adapter_factory=factory,
        input_fn=lambda _prompt: next(answers),
        stdout=out,
        stderr=err,
    )
    assert code == 0, err.getvalue()
    output_text = out.getvalue()
    channel_id = _extract_value(output_text, "Channel: ")
    task_id = _extract_value(output_text, "Root task: ")
    assert "Status: completed" in output_text
    assert (ws / "outputs" / task_id / "plan.md").read_text(encoding="utf-8") == (
        "draft v2 security"
    )

    status_out = io.StringIO()
    assert main(["status", str(ws), task_id], stdout=status_out, stderr=io.StringIO()) == 0
    assert "status=completed" in status_out.getvalue()

    tx_out = io.StringIO()
    assert main(["transcript", str(ws), channel_id], stdout=tx_out, stderr=io.StringIO()) == 0
    tx_text = tx_out.getvalue()
    assert "[Human] Draft deployment plan" in tx_text
    assert "[Human] Add security notes." in tx_text
    assert "[Teammate Strategist] Updated draft with security notes." in tx_text


def test_cli_resume_and_cancel_commands(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    _create_workspace(ws)

    # First run pauses on HTTP 429.
    pause_adapter = FakeWorkerAdapter(
        responses=[
            TurnResult.failure(
                TurnError(
                    kind=AdapterErrorKind.USAGE_LIMIT,
                    message="HTTP 429 usage_limit",
                    status_code=429,
                )
            )
        ]
    )
    run_out = io.StringIO()
    code_pause = main(
        ["run", str(ws), "Do work", "--skip-model-check"],
        environ={},
        adapter_factory=lambda _h, _w: pause_adapter,
        stdout=run_out,
        stderr=io.StringIO(),
    )
    assert code_pause == 2
    task_id = _extract_value(run_out.getvalue(), "Root task: ")
    assert "Status: paused" in run_out.getvalue()

    # Cancel a second paused task tree.
    pause_adapter_2 = FakeWorkerAdapter(
        responses=[
            TurnResult.failure(
                TurnError(kind=AdapterErrorKind.TIMEOUT, message="timed out", retryable=True)
            )
        ]
    )
    run_out_2 = io.StringIO()
    assert (
        main(
            ["run", str(ws), "Second task", "--skip-model-check"],
            environ={},
            adapter_factory=lambda _h, _w: pause_adapter_2,
            stdout=run_out_2,
            stderr=io.StringIO(),
        )
        == 2
    )
    task_id_2 = _extract_value(run_out_2.getvalue(), "Root task: ")
    cancel_out = io.StringIO()
    assert main(["cancel", str(ws), task_id_2], stdout=cancel_out, stderr=io.StringIO()) == 0
    assert task_id_2 in cancel_out.getvalue()

    # Resume first task to completion.
    resume_adapter = FakeWorkerAdapter(
        responses=[
            json.dumps({"reply": "Completed on resume.", "action": "final", "artifacts": []})
        ]
    )
    resume_out = io.StringIO()
    code_resume = main(
        ["resume", str(ws), task_id, "--skip-model-check"],
        environ={},
        adapter_factory=lambda _h, _w: resume_adapter,
        input_fn=lambda _prompt: "a",
        stdout=resume_out,
        stderr=io.StringIO(),
    )
    assert code_resume == 0
    assert "Status: completed" in resume_out.getvalue()
