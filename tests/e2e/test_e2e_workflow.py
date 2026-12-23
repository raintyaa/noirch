"""End-to-end acceptance tests for Noirch v1.0 using examples/demo-workspace."""

from __future__ import annotations

import io
import json
import shutil
from pathlib import Path

from noirch.adapters.fake import FakeWorkerAdapter
from noirch.cli import main
from noirch.domain.models import AuthorKind, TaskStatus
from noirch.store.db import initialize_database, open_database
from noirch.store.repository import StateRepository

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_WORKSPACE = REPO_ROOT / "examples" / "demo-workspace"


def _copy_demo_workspace(tmp_path: Path) -> Path:
    dst = tmp_path / "demo-workspace"
    shutil.copytree(DEMO_WORKSPACE, dst)
    return dst


def _extract_value(text: str, prefix: str) -> str:
    for line in text.splitlines():
        if line.startswith(prefix):
            return line.removeprefix(prefix).strip()
    raise AssertionError(f"Line starting with {prefix!r} not found in:\n{text}")


def test_e2e_demo_workspace_check_collab_revision_and_approve(tmp_path: Path) -> None:
    ws = _copy_demo_workspace(tmp_path)

    # Check succeeds when router advertises both configured models.
    check_ok_out = io.StringIO()
    assert (
        main(
            ["check", str(ws)],
            environ={},
            adapter_factory=lambda _h, _w: FakeWorkerAdapter(
                available_models={"ag/gemini-4-argon-high", "ag/claude-sonnet-5-5"}
            ),
            stdout=check_ok_out,
            stderr=io.StringIO(),
        )
        == 0
    )
    assert "models=validated" in check_ok_out.getvalue()

    # Check fails clearly when a configured model ID is missing.
    check_err = io.StringIO()
    assert (
        main(
            ["check", str(ws)],
            environ={},
            adapter_factory=lambda _h, _w: FakeWorkerAdapter(
                available_models={"ag/gemini-4-argon-high"}
            ),
            stdout=io.StringIO(),
            stderr=check_err,
        )
        == 1
    )
    assert "ag/claude-sonnet-5-5" in check_err.getvalue()

    # Full run: strategist -> assign critic -> reply -> reject w/ feedback -> approve final.
    adapter = FakeWorkerAdapter(
        by_agent={
            "strategist": [
                json.dumps(
                    {
                        "reply": "Critic, please check this initial rollout plan.",
                        "action": "assign",
                        "target": "critic",
                    }
                ),
                json.dumps(
                    {
                        "reply": "Initial final draft incorporating critique.",
                        "action": "final",
                        "artifacts": [{"name": "plan.md", "content": "# Plan v1\n"}],
                    }
                ),
                json.dumps(
                    {
                        "reply": "Revised final plan with rollback checklist.",
                        "action": "final",
                        "artifacts": [
                            {"name": "plan.md", "content": "# Plan v2\n\n## Rollback Checklist\n"}
                        ],
                    }
                ),
            ],
            "critic": [
                json.dumps(
                    {
                        "reply": "Add explicit owner roles and risk mitigations.",
                        "action": "reply",
                    }
                )
            ],
        },
        available_models={"ag/gemini-4-argon-high", "ag/claude-sonnet-5-5"},
    )
    answers = iter(["r", "Add rollback checklist", "a"])
    run_out = io.StringIO()
    run_err = io.StringIO()

    code = main(
        ["run", str(ws), "Design a rollout plan"],
        environ={},
        adapter_factory=lambda _h, _w: adapter,
        input_fn=lambda _prompt: next(answers),
        stdout=run_out,
        stderr=run_err,
    )
    assert code == 0, run_err.getvalue()
    channel_id = _extract_value(run_out.getvalue(), "Channel: ")
    root_task_id = _extract_value(run_out.getvalue(), "Root task: ")

    artifact = ws / "outputs" / root_task_id / "plan.md"
    assert artifact.is_file()
    assert "## Rollback Checklist" in artifact.read_text(encoding="utf-8")

    status_out = io.StringIO()
    assert main(["status", str(ws), root_task_id], stdout=status_out, stderr=io.StringIO()) == 0
    assert "status=completed" in status_out.getvalue()

    tx_out = io.StringIO()
    assert main(["transcript", str(ws), channel_id], stdout=tx_out, stderr=io.StringIO()) == 0
    tx_text = tx_out.getvalue()
    assert "[Human] Design a rollout plan" in tx_text
    assert "[Teammate Strategist]" in tx_text
    assert "[Teammate Critic]" in tx_text
    assert "[Human] Add rollback checklist" in tx_text


def test_e2e_crash_mid_run_resume_without_duplicate_messages(tmp_path: Path) -> None:
    ws = _copy_demo_workspace(tmp_path)
    db_path = ws / ".noirch" / "state.db"

    # Simulate an abrupt process crash after turn 1 committed and while task is still `running`.
    conn = open_database(db_path)
    initialize_database(conn)
    repo = StateRepository(conn)
    repo.create_channel_with_root_task(
        channel_id="ch-crash",
        workspace_name="demo-workspace",
        lead_agent_id="strategist",
        task_id="task-crash",
        owner_agent_id="strategist",
        human_message_id="msg-human",
        human_content="Create launch guide",
        command_id="cmd-crash-root",
        isolation_path="outputs/task-crash",
        now="2026-12-23T04:00:00+00:00",
    )
    assert repo.claim_task("task-crash", now="2026-12-23T04:00:01+00:00") is True
    repo.append_message(
        message_id="msg-turn-1",
        channel_id="ch-crash",
        task_id="task-crash",
        author_kind=AuthorKind.AGENT,
        author_id="strategist",
        content="Saved draft before crash.",
        command_id="task-crash:turn:1",
        now="2026-12-23T04:00:02+00:00",
    )
    repo.update_task_state(
        "task-crash",
        status=TaskStatus.RUNNING,
        turn_count=1,
        now="2026-12-23T04:00:02+00:00",
    )
    conn.close()

    # Wait: task-crash was `running` when the process crashed.
    # First `resume` reconciles it to `paused` and immediately requeues/runs it to completion.
    resume_adapter = FakeWorkerAdapter(
        responses=[
            json.dumps(
                {
                    "reply": "Recovered and finalized.",
                    "action": "final",
                    "artifacts": [{"name": "guide.md", "content": "# Launch Guide\n"}],
                }
            )
        ],
        available_models={"ag/gemini-4-argon-high", "ag/claude-sonnet-5-5"},
    )
    resume_out = io.StringIO()
    resume_err = io.StringIO()
    code = main(
        ["resume", str(ws), "task-crash", "--skip-model-check"],
        environ={},
        adapter_factory=lambda _h, _w: resume_adapter,
        input_fn=lambda _prompt: "a",
        stdout=resume_out,
        stderr=resume_err,
    )
    # Note: resume_task calls reconcile_on_startup BEFORE reading `task`,
    # so it turns `running` -> `paused` ("interrupted"), THEN sees PAUSED and requeues it!
    assert code == 0, resume_err.getvalue()
    assert (ws / "outputs" / "task-crash" / "guide.md").read_text(encoding="utf-8") == (
        "# Launch Guide\n"
    )

    conn_check = open_database(db_path)
    try:
        repo_check = StateRepository(conn_check)
        interrupted = [
            e for e in repo_check.list_events("ch-crash") if e.type == "task_interrupted"
        ]
        assert len(interrupted) == 1
        msgs = repo_check.list_messages("ch-crash")
        cmd_ids = [m.command_id for m in msgs if m.command_id is not None]
        assert len(cmd_ids) == len(set(cmd_ids))
        assert [m.content for m in msgs] == [
            "Create launch guide",
            "Saved draft before crash.",
            "Recovered and finalized.",
        ]
    finally:
        conn_check.close()


def test_e2e_max_turns_limit_reached_escalation_via_cli(tmp_path: Path) -> None:
    ws = _copy_demo_workspace(tmp_path)
    yaml_path = ws / "workspace.yaml"
    yaml_text = yaml_path.read_text(encoding="utf-8")
    yaml_path.write_text(
        yaml_text.replace("max_turns_per_task: 8", "max_turns_per_task: 1"),
        encoding="utf-8",
    )

    adapter = FakeWorkerAdapter(
        by_agent={
            "strategist": [
                json.dumps(
                    {
                        "reply": "Critic, review this.",
                        "action": "assign",
                        "target": "critic",
                    }
                ),
                json.dumps(
                    {
                        "reply": "Final after human extended limit.",
                        "action": "final",
                        "artifacts": [{"name": "extended.md", "content": "done"}],
                    }
                ),
            ],
            "critic": [
                json.dumps({"reply": "Reviewed cleanly.", "action": "reply"}),
            ],
        },
        available_models={"ag/gemini-4-argon-high", "ag/claude-sonnet-5-5"},
    )
    answers = iter(["e", "a"])
    out = io.StringIO()
    err = io.StringIO()
    code = main(
        ["run", str(ws), "Test limit gate", "--skip-model-check"],
        environ={},
        adapter_factory=lambda _h, _w: adapter,
        input_fn=lambda _prompt: next(answers),
        stdout=out,
        stderr=err,
    )
    assert code == 0, err.getvalue()
    assert "Action: limit_reached" in out.getvalue()
    assert "Status: completed" in out.getvalue()
    task_id = _extract_value(out.getvalue(), "Root task: ")
    assert (ws / "outputs" / task_id / "extended.md").read_text(encoding="utf-8") == "done"
