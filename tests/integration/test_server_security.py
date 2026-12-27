"""Security contract tests for the local Noirch FastAPI + WebSocket control plane."""

from __future__ import annotations

import io
import json
import time
from pathlib import Path
from typing import cast

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from noirch.adapters.fake import FakeWorkerAdapter
from noirch.cli import main
from noirch.config import REDACTED
from noirch.domain.models import AgentSpec, WorkspaceLimits
from noirch.server.app import create_app
from noirch.server.security import ServerConfig
from noirch.workspace.loader import WorkspaceConfig

TEST_TOKEN = "secret-per-boot-token-98765"


def _auth_headers(token: str = TEST_TOKEN) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _http(client: TestClient) -> httpx.Client:
    return cast(httpx.Client, cast(object, client))


def _make_workspace(tmp_path: Path) -> WorkspaceConfig:
    ws = tmp_path / "ws"
    (ws / "agents").mkdir(parents=True, exist_ok=True)
    (ws / "agents" / "s.md").write_text("Plan clearly.", encoding="utf-8")
    (ws / "workspace.yaml").write_text(
        """
version: 1
name: sec-serve
lead_agent: strategist
approval_on:
  - finalize
agents:
  - id: strategist
    name: Strategist
    role: Plans deliverables
    prompt_file: agents/s.md
    model: ag/gemini-4-neon-high
""".lstrip(),
        encoding="utf-8",
    )
    return WorkspaceConfig(
        root_dir=ws.resolve(),
        name="sec-serve",
        lead_agent_id="strategist",
        approval_on=frozenset({"finalize"}),
        limits=WorkspaceLimits(),
        agents=(
            AgentSpec(
                id="strategist",
                name="Strategist",
                role="Plans deliverables",
                model="ag/gemini-4-neon-high",
                system_prompt="Plan clearly.",
            ),
        ),
    )


def test_server_config_refuses_non_loopback_and_masks_token() -> None:
    with pytest.raises(ValueError, match="non-loopback"):
        ServerConfig(host="0.0.0.0", port=8765, token=TEST_TOKEN)

    cfg = ServerConfig(host="127.0.0.1", port=8765, token=TEST_TOKEN)
    assert TEST_TOKEN not in repr(cfg)
    assert REDACTED in repr(cfg)


def test_rest_and_ws_reject_missing_token_and_disallowed_origin(tmp_path: Path) -> None:
    ws = _make_workspace(tmp_path)
    cfg = ServerConfig(host="127.0.0.1", port=8765, token=TEST_TOKEN)
    app = create_app(workspace=ws, server_config=cfg, adapter=FakeWorkerAdapter())

    with TestClient(app) as client:
        http = _http(client)

        # Missing / wrong bearer token -> 401.
        assert http.get("/api/health").status_code == 401
        assert http.get("/api/health", headers=_auth_headers("wrong-token")).status_code == 401

        # Disallowed browser Origin -> 403 even with valid token.
        bad_origin_resp = http.get(
            "/api/health",
            headers={**_auth_headers(), "Origin": "https://evil.example"},
        )
        assert bad_origin_resp.status_code == 403

        # Allowed Tauri origin + valid token -> 200.
        ok_tauri = http.get(
            "/api/health",
            headers={**_auth_headers(), "Origin": "http://tauri.localhost"},
        )
        assert ok_tauri.status_code == 200

        # WebSocket missing token -> closed with 4401.
        with pytest.raises(WebSocketDisconnect) as exc_unauth:
            with client.websocket_connect("/ws/events"):
                pass
        assert exc_unauth.value.code == 4401

        # WebSocket disallowed Origin even with valid token -> closed with 1008.
        with pytest.raises(WebSocketDisconnect) as exc_origin:
            with client.websocket_connect(
                f"/ws/events?token={TEST_TOKEN}",
                headers={"Origin": "https://evil.example"},
            ):
                pass
        assert exc_origin.value.code == 1008

        # WebSocket allowed Tauri origin + valid token -> accepted cleanly.
        with client.websocket_connect(
            f"/ws/events?token={TEST_TOKEN}",
            headers={"Origin": "http://tauri.localhost"},
        ):
            pass


def test_artifact_traversal_blocked_and_double_approval_returns_409(tmp_path: Path) -> None:
    ws = _make_workspace(tmp_path)
    cfg = ServerConfig(host="127.0.0.1", port=8765, token=TEST_TOKEN)
    adapter = FakeWorkerAdapter(
        responses=[
            json.dumps(
                {
                    "reply": "Ready.",
                    "action": "final",
                    "artifacts": [{"name": "ok.md", "content": "safe"}],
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
                json={"request": "Security check"},
            ).json(),
        )
        channel_id = str(created["channel_id"])
        task_id = str(created["root_task_id"])

        # Wait for pending approval.
        approval_id = ""
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            items = cast(
                list[dict[str, object]],
                http.get(
                    f"/api/approvals/pending?channel_id={channel_id}",
                    headers=_auth_headers(),
                ).json(),
            )
            if items:
                approval_id = str(items[0]["id"])
                break
            time.sleep(0.05)
        assert approval_id != ""

        # Traversal attempts on artifact endpoint must be rejected (400 or 404).
        for bad_name in ("..%2Fsecret.md", "sub%2Ffile.md", ".."):
            resp = http.get(
                f"/api/tasks/{task_id}/artifacts/{bad_name}",
                headers=_auth_headers(),
            )
            assert resp.status_code in {400, 404}

        # Resolve once (200), second attempt must return 409.
        first = http.post(
            f"/api/approvals/{approval_id}/respond",
            headers=_auth_headers(),
            json={"choice": "approve"},
        )
        assert first.status_code == 200

        second = http.post(
            f"/api/approvals/{approval_id}/respond",
            headers=_auth_headers(),
            json={"choice": "reject", "feedback": "late"},
        )
        assert second.status_code == 409


def test_cli_serve_rejects_non_loopback_and_hides_env_injected_token(tmp_path: Path) -> None:
    ws = _make_workspace(tmp_path)

    # Non-loopback host rejected with exit 1.
    err_bad = io.StringIO()
    code_bad = main(
        ["serve", str(ws.root_dir), "--host", "0.0.0.0", "--skip-model-check"],
        environ={},
        stdout=io.StringIO(),
        stderr=err_bad,
    )
    assert code_bad == 1
    assert "non-loopback" in err_bad.getvalue()

    # Env-injected token MUST NOT be echoed to stdout (sidecar safety).
    recorded_cfg: list[ServerConfig] = []

    def fake_runner(_app: FastAPI, server_config: ServerConfig) -> None:
        recorded_cfg.append(server_config)

    out_env = io.StringIO()
    code_ok = main(
        ["serve", str(ws.root_dir), "--port", "8799", "--skip-model-check"],
        environ={"NOIRCH_SERVER_TOKEN": TEST_TOKEN},
        adapter_factory=lambda _h, _w: FakeWorkerAdapter(),
        serve_runner=fake_runner,
        stdout=out_env,
        stderr=io.StringIO(),
    )
    assert code_ok == 0
    assert "NOIRCH_READY url=http://127.0.0.1:8799" in out_env.getvalue()
    assert TEST_TOKEN not in out_env.getvalue()
    assert len(recorded_cfg) == 1
    assert recorded_cfg[0].token_from_env is True
