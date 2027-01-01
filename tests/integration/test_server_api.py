"""Functional integration tests for Noirch FastAPI control plane and /ws/events."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import cast

import httpx
from fastapi.testclient import TestClient

from noirch.adapters.fake import FakeWorkerAdapter
from noirch.domain.models import AgentSpec, WorkspaceLimits
from noirch.server.app import create_app
from noirch.server.security import ServerConfig
from noirch.workspace.loader import WorkspaceConfig

TEST_TOKEN = "test-noirch-local-token-abc123"


def _auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TEST_TOKEN}"}


def _http(client: TestClient) -> httpx.Client:
    return cast(httpx.Client, cast(object, client))


def _make_workspace(tmp_path: Path) -> WorkspaceConfig:
    ws = tmp_path / "ws"
    ws.mkdir(parents=True, exist_ok=True)
    return WorkspaceConfig(
        root_dir=ws.resolve(),
        name="serve-demo",
        lead_agent_id="strategist",
        approval_on=frozenset({"finalize"}),
        limits=WorkspaceLimits(),
        agents=(
            AgentSpec(
                id="strategist",
                name="Strategist",
                role="Plans deliverables",
                model="ag/gemini-4-neon-high",
                system_prompt="Plan cleanly.",
            ),
            AgentSpec(
                id="critic",
                name="Critic",
                role="Reviews drafts",
                model="ag/claude-sonnet-5-5",
                system_prompt="Review carefully.",
            ),
        ),
    )


def _wait_for_pending_approval(client: TestClient, channel_id: str) -> dict[str, object]:
    http = _http(client)
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        resp = http.get(
            f"/api/approvals/pending?channel_id={channel_id}",
            headers=_auth_headers(),
        )
        assert resp.status_code == 200
        items = cast(list[dict[str, object]], resp.json())
        if items:
            return items[0]
        time.sleep(0.05)
    raise AssertionError("Timed out waiting for pending approval.")


def _wait_for_task_status(client: TestClient, channel_id: str, expected: str) -> None:
    http = _http(client)
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        resp = http.get(f"/api/tasks?channel_id={channel_id}", headers=_auth_headers())
        assert resp.status_code == 200
        tasks = cast(list[dict[str, object]], resp.json())
        root = next((t for t in tasks if t["parent_task_id"] is None), None)
        if root is not None and root["status"] == expected:
            return
        time.sleep(0.05)
    raise AssertionError(f"Timed out waiting for root task status '{expected}'.")


def test_health_workspace_and_model_check(tmp_path: Path) -> None:
    ws = _make_workspace(tmp_path)
    cfg = ServerConfig(host="127.0.0.1", port=8765, token=TEST_TOKEN)
    adapter = FakeWorkerAdapter(available_models={"ag/gemini-4-neon-high"})
    app = create_app(workspace=ws, server_config=cfg, adapter=adapter)

    with TestClient(app) as client:
        http = _http(client)
        h = http.get("/api/health", headers=_auth_headers())
        assert h.status_code == 200
        assert h.json()["status"] == "ok"
        assert h.json()["workspace"] == "serve-demo"

        w = http.get("/api/workspace", headers=_auth_headers())
        assert w.status_code == 200
        assert len(w.json()["agents"]) == 2

        chk = http.post("/api/workspace/check", headers=_auth_headers())
        assert chk.status_code == 200
        assert chk.json() == {
            "ok": False,
            "missing_models": ["ag/claude-sonnet-5-5"],
            "error": None,
        }


def test_full_async_approval_reject_approve_artifacts_and_ws_replay(tmp_path: Path) -> None:
    ws = _make_workspace(tmp_path)
    cfg = ServerConfig(host="127.0.0.1", port=8765, token=TEST_TOKEN)
    adapter = FakeWorkerAdapter(
        by_agent={
            "strategist": [
                json.dumps(
                    {
                        "reply": "Draft v1 ready.",
                        "action": "final",
                        "artifacts": [{"name": "plan.md", "content": "# Plan v1\n"}],
                    }
                ),
                json.dumps(
                    {
                        "reply": "Draft v2 with rollback.",
                        "action": "final",
                        "artifacts": [{"name": "plan.md", "content": "# Plan v2 rollback\n"}],
                    }
                ),
            ]
        }
    )
    app = create_app(workspace=ws, server_config=cfg, adapter=adapter)

    with TestClient(app) as client:
        http = _http(client)
        create_resp = http.post(
            "/api/tasks",
            headers=_auth_headers(),
            json={"request": "Write rollout plan"},
        )
        assert create_resp.status_code == 201
        created = cast(dict[str, object], create_resp.json())
        channel_id = str(created["channel_id"])
        root_task_id = str(created["root_task_id"])

        apr1 = _wait_for_pending_approval(client, channel_id)
        apr1_id = str(apr1["id"])

        # Reject with feedback -> triggers revision turn.
        rej_resp = http.post(
            f"/api/approvals/{apr1_id}/respond",
            headers=_auth_headers(),
            json={"choice": "reject", "feedback": "Add rollback section."},
        )
        assert rej_resp.status_code == 200

        # Wait for second pending approval (different ID).
        deadline = time.monotonic() + 5.0
        apr2_id = ""
        while time.monotonic() < deadline:
            cur = _wait_for_pending_approval(client, channel_id)
            if str(cur["id"]) != apr1_id:
                apr2_id = str(cur["id"])
                break
            time.sleep(0.05)
        assert apr2_id != ""

        app_resp = http.post(
            f"/api/approvals/{apr2_id}/respond",
            headers=_auth_headers(),
            json={"choice": "approve"},
        )
        assert app_resp.status_code == 200
        _wait_for_task_status(client, channel_id, "completed")

        # Verify channels, transcript, and artifact endpoints.
        channels = cast(
            list[dict[str, object]],
            http.get("/api/channels", headers=_auth_headers()).json(),
        )
        assert len(channels) == 1
        assert channels[0]["root_status"] == "completed"

        tx_resp = http.get(f"/api/channels/{channel_id}/transcript", headers=_auth_headers())
        assert tx_resp.status_code == 200
        labels = [str(m["author_label"]) for m in cast(list[dict[str, object]], tx_resp.json())]
        assert "[Human]" in labels
        assert "[Teammate Strategist]" in labels

        art_list = http.get(f"/api/tasks/{root_task_id}/artifacts", headers=_auth_headers())
        assert art_list.status_code == 200
        assert [a["name"] for a in cast(list[dict[str, object]], art_list.json())] == ["plan.md"]

        art_body = http.get(
            f"/api/tasks/{root_task_id}/artifacts/plan.md",
            headers=_auth_headers(),
        )
        assert art_body.status_code == 200
        assert art_body.json()["content"] == "# Plan v2 rollback\n"

        # Verify WebSocket event stream and after_seq cursor replay.
        with client.websocket_connect(
            f"/ws/events?token={TEST_TOKEN}&after_seq=0&channel_id={channel_id}"
        ) as ws_conn:
            first_ev = cast(dict[str, object], ws_conn.receive_json())
            second_ev = cast(dict[str, object], ws_conn.receive_json())
            first_seq = int(cast(int, first_ev["seq"]))
            second_seq = int(cast(int, second_ev["seq"]))
            assert second_seq > first_seq

        with client.websocket_connect(
            f"/ws/events?token={TEST_TOKEN}&after_seq={first_seq}&channel_id={channel_id}"
        ) as ws_conn_replay:
            replayed = cast(dict[str, object], ws_conn_replay.receive_json())
            assert int(cast(int, replayed["seq"])) == second_seq


def test_cancel_pending_task_via_api(tmp_path: Path) -> None:
    ws = _make_workspace(tmp_path)
    cfg = ServerConfig(host="127.0.0.1", port=8765, token=TEST_TOKEN)
    adapter = FakeWorkerAdapter(
        responses=[
            json.dumps(
                {
                    "reply": "Waiting for approval.",
                    "action": "final",
                    "artifacts": [{"name": "x.md", "content": "x"}],
                }
            )
        ]
    )
    app = create_app(workspace=ws, server_config=cfg, adapter=adapter)

    with TestClient(app) as client:
        http = _http(client)
        created = cast(
            dict[str, object],
            http.post(
                "/api/tasks",
                headers=_auth_headers(),
                json={"request": "Cancel me"},
            ).json(),
        )
        channel_id = str(created["channel_id"])
        root_task_id = str(created["root_task_id"])
        _ = _wait_for_pending_approval(client, channel_id)

        cancel_resp = http.post(f"/api/tasks/{root_task_id}/cancel", headers=_auth_headers())
        assert cancel_resp.status_code == 200
        assert root_task_id in cast(list[str], cancel_resp.json()["cancelled_task_ids"])
        _wait_for_task_status(client, channel_id, "cancelled")


def test_ephemeral_stream_snapshot_updates_and_clears_via_ws(tmp_path: Path) -> None:
    import asyncio

    from noirch.adapters.base import StreamChunkCallback, TurnResult
    from noirch.domain.models import ContextPacket
    from noirch.server.service import OrchestratorService

    class _ControlledStreamAdapter:
        def __init__(self) -> None:
            self.started = asyncio.Event()
            self.release = asyncio.Event()

        def capabilities(self):
            from noirch.adapters.base import AdapterCapabilities

            return AdapterCapabilities(streaming=True, supports_cancel=True)

        async def list_models(self) -> set[str] | None:
            return None

        async def run_turn(
            self,
            packet: ContextPacket,
            cancel_event: asyncio.Event,
        ) -> TurnResult:
            return await self.run_turn_streaming(packet, cancel_event, on_chunk=lambda _d: None)

        async def run_turn_streaming(
            self,
            packet: ContextPacket,
            cancel_event: asyncio.Event,
            *,
            on_chunk: StreamChunkCallback,
        ) -> TurnResult:
            on_chunk("Halo ")
            self.started.set()
            while not self.release.is_set():
                if cancel_event.is_set():
                    from noirch.adapters.base import AdapterErrorKind, TurnError

                    return TurnResult.failure(
                        TurnError(kind=AdapterErrorKind.CANCELLED, message="Turn cancelled.")
                    )
                await asyncio.sleep(0.01)
            on_chunk("dunia!")
            return TurnResult.success('Halo dunia!\n```noirch-control\n{"action":"final"}\n```')

    async def _exercise() -> None:
        ws = _make_workspace(tmp_path)
        adapter = _ControlledStreamAdapter()
        service = OrchestratorService(workspace=ws, adapter=adapter)
        service.start()
        try:
            channel, _root = service.start_new_task("Test streaming")
            await asyncio.wait_for(adapter.started.wait(), timeout=2.0)

            streams = service.get_live_streams(channel.id)
            assert len(streams) == 1
            assert streams[0]["text"] == "Halo "
            assert service.stream_version > 0

            adapter.release.set()
            deadline = time.monotonic() + 2.0
            while service.get_live_streams(channel.id) and time.monotonic() < deadline:
                await asyncio.sleep(0.01)
            assert service.get_live_streams(channel.id) == []

            # Also verify cancel_task immediately clears any active live stream.
            adapter.started.clear()
            adapter.release.clear()
            ch2, root2 = service.start_new_task("Test cancel stream")
            await asyncio.wait_for(adapter.started.wait(), timeout=2.0)
            assert len(service.get_live_streams(ch2.id)) == 1
            service.cancel_task(root2.id)
            assert service.get_live_streams(ch2.id) == []
        finally:
            await service.close()

    asyncio.run(_exercise())
