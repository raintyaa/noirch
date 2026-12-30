"""Integration tests for channel follow-up tasks and channel deletion."""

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

TEST_TOKEN = "test-noirch-followup-delete-token"


def _auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TEST_TOKEN}"}


def _http(client: TestClient) -> httpx.Client:
    return cast(httpx.Client, cast(object, client))


def _make_workspace(
    root_dir: Path, *, approval_on: frozenset[str] = frozenset()
) -> WorkspaceConfig:
    root_dir.mkdir(parents=True, exist_ok=True)
    return WorkspaceConfig(
        root_dir=root_dir.resolve(),
        name="followup-demo",
        lead_agent_id="strategist",
        approval_on=approval_on,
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


def _wait_for_task_status(
    http: httpx.Client,
    channel_id: str,
    task_id: str,
    expected: str,
) -> None:
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        resp = http.get(f"/api/tasks?channel_id={channel_id}", headers=_auth_headers())
        assert resp.status_code == 200
        tasks = cast(list[dict[str, object]], resp.json())
        for task in tasks:
            if task["id"] == task_id and task["status"] == expected:
                return
        time.sleep(0.05)
    raise AssertionError(f"Timed out waiting for task {task_id} to reach {expected}.")


def test_followup_reuses_channel_and_preserves_context(tmp_path: Path) -> None:
    ws = _make_workspace(tmp_path / "ws")
    adapter = FakeWorkerAdapter(
        responses=[
            json.dumps(
                {
                    "reply": "Initial firewall draft complete.",
                    "action": "final",
                    "target": None,
                    "artifacts": [],
                }
            ),
            json.dumps(
                {
                    "reply": "Added comparison table.",
                    "action": "final",
                    "target": None,
                    "artifacts": [],
                }
            ),
        ]
    )
    app = create_app(
        workspace=ws,
        adapter=adapter,
        server_config=ServerConfig(token=TEST_TOKEN),
    )

    with TestClient(app) as client:
        http = _http(client)

        # Missing channel follow-up returns 404.
        missing = http.post(
            "/api/tasks",
            headers=_auth_headers(),
            json={"request": "Hello", "channel_id": "ch-does-not-exist"},
        )
        assert missing.status_code == 404

        first = http.post(
            "/api/tasks",
            headers=_auth_headers(),
            json={"request": "@strategist Susun draf Bab 3 firewall"},
        )
        assert first.status_code == 201
        first_data = cast(dict[str, object], first.json())
        channel_id = str(first_data["channel_id"])
        first_task_id = str(first_data["root_task_id"])
        _wait_for_task_status(http, channel_id, first_task_id, "completed")

        second = http.post(
            "/api/tasks",
            headers=_auth_headers(),
            json={
                "request": "@critic Tambahkan tabel perbandingan stateful vs stateless",
                "channel_id": channel_id,
            },
        )
        assert second.status_code == 201
        second_data = cast(dict[str, object], second.json())
        assert second_data["channel_id"] == channel_id
        second_task_id = str(second_data["root_task_id"])
        assert second_task_id != first_task_id
        _wait_for_task_status(http, channel_id, second_task_id, "completed")

        # Adapter's second call must include the prior conversation context.
        assert len(adapter.recorded_packets) == 2
        second_packet = adapter.recorded_packets[1]
        assert "Bab 3 firewall" in second_packet.user_prompt
        assert "Initial firewall draft complete." in second_packet.user_prompt

        # Channel summary keeps original title and reflects two tasks.
        ch_resp = http.get("/api/channels", headers=_auth_headers())
        assert ch_resp.status_code == 200
        channels = cast(list[dict[str, object]], ch_resp.json())
        assert len(channels) == 1
        assert channels[0]["task_count"] == 2
        assert channels[0]["title"] == "Susun draf Bab 3 firewall"
        assert channels[0]["root_status"] == "completed"


def test_followup_conflict_and_delete_channel_with_pending_approval(tmp_path: Path) -> None:
    ws = _make_workspace(tmp_path / "ws", approval_on=frozenset({"finalize"}))
    adapter = FakeWorkerAdapter(
        responses=[
            json.dumps(
                {
                    "reply": "Waiting for approval.",
                    "action": "final",
                    "target": None,
                    "artifacts": [],
                }
            )
        ]
    )
    app = create_app(
        workspace=ws,
        adapter=adapter,
        server_config=ServerConfig(token=TEST_TOKEN),
    )

    with TestClient(app) as client:
        http = _http(client)

        missing_del = http.delete("/api/channels/ch-missing", headers=_auth_headers())
        assert missing_del.status_code == 404

        created = http.post(
            "/api/tasks",
            headers=_auth_headers(),
            json={"request": "@strategist Draft pending approval"},
        )
        assert created.status_code == 201
        created_data = cast(dict[str, object], created.json())
        channel_id = str(created_data["channel_id"])
        task_id = str(created_data["root_task_id"])
        _wait_for_task_status(http, channel_id, task_id, "waiting_approval")

        # Cannot append follow-up while approval is pending.
        conflict = http.post(
            "/api/tasks",
            headers=_auth_headers(),
            json={"request": "@strategist Another task", "channel_id": channel_id},
        )
        assert conflict.status_code == 409

        # Deleting the active channel cancels cleanly and cascades all records.
        deleted = http.delete(f"/api/channels/{channel_id}", headers=_auth_headers())
        assert deleted.status_code == 200
        assert deleted.json() == {"channel_id": channel_id, "deleted": True}

        assert http.get("/api/channels", headers=_auth_headers()).json() == []
        assert (
            http.get(f"/api/channels/{channel_id}/transcript", headers=_auth_headers()).status_code
            == 404
        )
        assert (
            http.get(f"/api/tasks?channel_id={channel_id}", headers=_auth_headers()).status_code
            == 404
        )
        assert http.get("/api/approvals/pending", headers=_auth_headers()).json() == []
