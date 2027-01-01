"""Integration tests for image upload, preview auth, view_image tool, and cleanup."""

from __future__ import annotations

import base64
import io
import json
import time
from pathlib import Path
from typing import cast

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from noirch.adapters.fake import FakeWorkerAdapter
from noirch.domain.models import AgentSpec, ToolPermissionMode, ToolPermissions, WorkspaceLimits
from noirch.server.app import create_app
from noirch.server.security import ServerConfig
from noirch.workspace.loader import WorkspaceConfig

TEST_TOKEN = "vision-test-token-0123456789abcdef"


def _auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {TEST_TOKEN}"}


def _http(client: TestClient) -> httpx.Client:
    return cast(httpx.Client, cast(object, client))


def _png_bytes(color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(buf, format="PNG")
    return buf.getvalue()


def _make_workspace(tmp_path: Path) -> WorkspaceConfig:
    ws = tmp_path / "ws"
    ws.mkdir(parents=True, exist_ok=True)
    return WorkspaceConfig(
        root_dir=ws.resolve(),
        name="vision-demo",
        lead_agent_id="designer",
        approval_on=frozenset(),
        limits=WorkspaceLimits(),
        tools=ToolPermissions(
            enabled=True,
            read_only=ToolPermissionMode.AUTO,
            file_write=ToolPermissionMode.ASK,
            shell_exec=ToolPermissionMode.ASK,
        ),
        agents=(
            AgentSpec(
                id="designer",
                name="Designer",
                role="Reviews rendered frames",
                model="ag/claude-sonnet-5-5",
                system_prompt="Inspect rendered frames carefully.",
            ),
        ),
    )


def test_upload_preview_view_image_window_and_channel_delete_cleanup(tmp_path: Path) -> None:
    ws = _make_workspace(tmp_path)
    out_dir = ws.root_dir / "out"
    out_dir.mkdir()
    for idx in range(5):
        (out_dir / f"frame-{idx}.png").write_bytes(_png_bytes((idx * 40, 80, 120)))

    adapter = FakeWorkerAdapter(
        by_agent={
            "designer": [
                (
                    "Inspecting rendered frames.\n"
                    "```noirch-control\n"
                    + json.dumps(
                        {
                            "action": "tool",
                            "tool_calls": [
                                {"tool": "view_image", "args": {"path": f"out/frame-{idx}.png"}}
                                for idx in range(5)
                            ],
                        }
                    )
                    + "\n```"
                ),
                'All frames reviewed!\n```noirch-control\n{"action":"final","artifacts":[]}\n```',
            ]
        }
    )
    app = create_app(
        workspace=ws,
        server_config=ServerConfig(host="127.0.0.1", port=8765, token=TEST_TOKEN),
        adapter=adapter,
    )

    with TestClient(app) as client:
        http = _http(client)
        upload_b64 = base64.b64encode(_png_bytes((200, 30, 50))).decode("ascii")

        up_resp = http.post(
            "/api/attachments/images",
            headers=_auth(),
            json={
                "filename": "ref.png",
                "media_type": "image/png",
                "data_base64": upload_b64,
            },
        )
        assert up_resp.status_code == 201
        uploaded = cast(dict[str, object], up_resp.json())
        att_path = str(uploaded["path"])
        assert att_path.startswith(".noirch/attachments/")

        # Preview requires auth token via header or query param, and rejects traversal.
        assert http.get(f"/api/attachments/file?path={att_path}").status_code == 401
        ok_prev = http.get(f"/api/attachments/file?path={att_path}&token={TEST_TOKEN}")
        assert ok_prev.status_code == 200
        assert ok_prev.headers["content-type"] == "image/png"
        bad_prev = http.get(f"/api/attachments/file?path=../secret.png&token={TEST_TOKEN}")
        assert bad_prev.status_code == 400

        # Submit task with attachment only (empty text allowed).
        task_resp = http.post(
            "/api/tasks",
            headers=_auth(),
            json={"request": "", "attachments": [att_path]},
        )
        assert task_resp.status_code == 201
        channel_id = str(cast(dict[str, object], task_resp.json())["channel_id"])

        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            tasks = cast(
                list[dict[str, object]],
                http.get(f"/api/tasks?channel_id={channel_id}", headers=_auth()).json(),
            )
            if tasks and tasks[0]["status"] == "completed":
                break
            time.sleep(0.05)
        else:
            raise AssertionError("Timed out waiting for vision task to complete.")

        # Turn 1 saw the uploaded ref image; turn 2 saw the 4 newest inspected frames (capped at 4).
        assert len(adapter.recorded_packets) == 2
        assert [img.path for img in adapter.recorded_packets[0].images] == [att_path]
        assert [img.path for img in adapter.recorded_packets[1].images] == [
            "out/frame-1.png",
            "out/frame-2.png",
            "out/frame-3.png",
            "out/frame-4.png",
        ]

        # Deleting the channel removes .noirch/attachments/ file but keeps project out/*.png files.
        del_resp = http.delete(f"/api/channels/{channel_id}", headers=_auth())
        assert del_resp.status_code == 200
        assert not (ws.root_dir / att_path).exists()
        assert (out_dir / "frame-0.png").exists()
