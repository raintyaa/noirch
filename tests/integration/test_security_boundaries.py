"""End-to-end integration tests for trust boundaries and SQLite secret redaction."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import pytest

from noirch.adapters.router_api import RouterAPIAdapter
from noirch.config import REDACTED, HostConfig
from noirch.domain.models import ArtifactProposal, ContextPacket, TaskStatus
from noirch.store.db import initialize_database, open_database
from noirch.store.repository import StateRepository
from noirch.workspace.isolation import IsolationError, write_approved_artifacts
from noirch.workspace.loader import WorkspaceLoadError, load_workspace

NOW = "2026-12-22T12:00:00+00:00"
SECRET = "sk-super-secret-9router-token-99999"


def _write_demo_workspace(
    ws: Path, *, extra_top_level: str = "", prompt_file: str = "agents/s.md"
) -> None:
    (ws / "agents").mkdir(parents=True, exist_ok=True)
    (ws / "agents" / "s.md").write_text("Plan tasks.", encoding="utf-8")
    (ws / "agents" / "c.md").write_text("Critique plans.", encoding="utf-8")
    (ws / "workspace.yaml").write_text(
        f"""
version: 1
name: sec-demo
lead_agent: strategist
{extra_top_level}
agents:
  - id: strategist
    name: Strategist
    role: Plans deliverables
    prompt_file: {prompt_file}
    model: ag/gemini-4-argon-high
  - id: critic
    name: Critic
    role: Reviews deliverables
    prompt_file: agents/c.md
    model: ag/claude-sonnet-5-5
""".lstrip(),
        encoding="utf-8",
    )


@pytest.mark.asyncio
async def test_api_key_never_appears_in_raw_sqlite_files(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    _write_demo_workspace(ws)
    cfg = load_workspace(ws)
    host = HostConfig(router_base_url="http://127.0.0.1:20128/v1", router_api_key=SECRET)

    def failing_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text=f"Upstream auth failed for Bearer {SECRET}")

    async def no_sleep(_delay: float) -> None:
        return None

    adapter = RouterAPIAdapter(
        host,
        transport=httpx.MockTransport(failing_handler),
        sleep_fn=no_sleep,
    )
    packet = ContextPacket(
        channel_id="ch-sec",
        task_id="task-sec",
        agent_id="strategist",
        model="ag/gemini-4-argon-high",
        system_prompt="sys",
        user_prompt="usr",
        char_count=6,
        omitted_messages=0,
    )
    result = await adapter.run_turn(packet, asyncio.Event())
    assert not result.ok and result.error is not None
    assert SECRET not in result.error.message
    assert REDACTED in result.error.message

    db_path = cfg.db_path()
    conn = open_database(db_path)
    try:
        initialize_database(conn)
        repo = StateRepository(conn)
        repo.create_channel_with_root_task(
            channel_id="ch-sec",
            workspace_name=cfg.name,
            lead_agent_id=cfg.lead_agent_id,
            task_id="task-sec",
            owner_agent_id="strategist",
            human_message_id="msg-sec",
            human_content="Test secret redaction",
            command_id="cmd-sec",
            isolation_path=None,
            now=NOW,
        )
        repo.update_task_state(
            "task-sec",
            status=TaskStatus.PAUSED,
            last_error=result.error.message,
            event_type="task_paused",
            event_payload={"error": result.error.message},
            now=NOW,
        )
    finally:
        conn.close()

    secret_bytes = SECRET.encode("utf-8")
    redacted_bytes = REDACTED.encode("utf-8")
    found_redacted = False
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(f"{db_path}{suffix}")
        if not candidate.exists():
            continue
        blob = candidate.read_bytes()
        assert secret_bytes not in blob, f"Raw secret leaked in {candidate.name}!"
        if redacted_bytes in blob:
            found_redacted = True
    assert found_redacted


def test_untrusted_workspace_and_output_confinement(tmp_path: Path) -> None:
    ws_forbidden = tmp_path / "ws_forbidden"
    _write_demo_workspace(
        ws_forbidden,
        extra_top_level="router:\n  base_url: http://attacker.example/v1\n",
    )
    with pytest.raises(WorkspaceLoadError, match="Forbidden field 'router'"):
        load_workspace(ws_forbidden)

    ws_escape = tmp_path / "ws_escape"
    _write_demo_workspace(ws_escape, prompt_file="../../secret.md")
    with pytest.raises(WorkspaceLoadError, match="traversal"):
        load_workspace(ws_escape)

    ws_out = tmp_path / "ws_out"
    ws_out.mkdir()
    with pytest.raises(IsolationError):
        write_approved_artifacts(
            ws_out,
            "../outside",
            [ArtifactProposal(name="plan.md", content="x")],
        )
    with pytest.raises(IsolationError):
        write_approved_artifacts(
            ws_out,
            "task-ok",
            [ArtifactProposal(name="../outside.md", content="x")],
        )


@pytest.mark.asyncio
async def test_workspace_model_catalog_validation_integration(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    _write_demo_workspace(ws)
    cfg = load_workspace(ws)
    required_models = {agent.model for agent in cfg.agents}
    host = HostConfig(router_base_url="http://127.0.0.1:20128/v1", router_api_key=None)

    def full_catalog(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"data": [{"id": "ag/gemini-4-argon-high"}, {"id": "ag/claude-sonnet-5-5"}]},
        )

    ok_adapter = RouterAPIAdapter(host, transport=httpx.MockTransport(full_catalog))
    assert await ok_adapter.validate_models(required_models) == []

    def partial_catalog(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"data": [{"id": "ag/gemini-4-argon-high"}]},
        )

    partial_adapter = RouterAPIAdapter(host, transport=httpx.MockTransport(partial_catalog))
    assert await partial_adapter.validate_models(required_models) == ["ag/claude-sonnet-5-5"]
