"""Integration tests for workspace inspect, init, open, recent, and WS switch events."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import httpx
from fastapi.testclient import TestClient

from noirch.adapters.fake import FakeWorkerAdapter
from noirch.server.app import create_app
from noirch.server.security import ServerConfig
from noirch.workspace import RecentWorkspacesStore, init_workspace

TOKEN = "slice-d-test-token-0123456789abcdef"


def _http(client: TestClient) -> httpx.Client:
    return cast(httpx.Client, cast(object, client))


def _auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


def test_workspace_lifecycle_endpoints_and_ws_switch_event(tmp_path: Path) -> None:
    ws_one_dir = tmp_path / "ws-one"
    ws_one = init_workspace(ws_one_dir, name="Alpha Project", template="general", layout="root")
    ws_two_dir = tmp_path / "ws-two"
    empty_dir = tmp_path / "empty-dir"
    empty_dir.mkdir()
    recent_store = RecentWorkspacesStore(tmp_path / "recent.json")

    app = create_app(
        workspace=ws_one,
        server_config=ServerConfig(host="127.0.0.1", port=8765, token=TOKEN, token_from_env=True),
        adapter=FakeWorkerAdapter(),
        recent_store=recent_store,
    )

    with TestClient(app) as client:
        http = _http(client)

        # Unauthenticated calls remain blocked.
        assert http.get("/api/workspaces/recent").status_code == 401
        assert (
            http.post("/api/workspaces/inspect", json={"path": str(empty_dir)}).status_code == 401
        )

        # Inspect empty folder vs existing workspace.
        empty_resp = http.post(
            "/api/workspaces/inspect",
            headers=_auth(),
            json={"path": str(empty_dir)},
        )
        assert empty_resp.status_code == 200
        assert empty_resp.json()["has_workspace"] is False
        assert empty_resp.json()["exists"] is True

        alpha_resp = http.post(
            "/api/workspaces/inspect",
            headers=_auth(),
            json={"path": str(ws_one_dir)},
        )
        assert alpha_resp.status_code == 200
        assert alpha_resp.json()["has_workspace"] is True
        assert alpha_resp.json()["workspace_name"] == "Alpha Project"

        # Init + switch inside a live WebSocket listener.
        with client.websocket_connect(f"/ws/events?token={TOKEN}&after_seq=0") as ws:
            init_resp = http.post(
                "/api/workspaces/init",
                headers=_auth(),
                json={
                    "path": str(ws_two_dir),
                    "name": "Beta Coding",
                    "template": "coding",
                    "layout": "hidden",
                    "create_dir": True,
                },
            )
            assert init_resp.status_code == 201
            assert init_resp.json()["name"] == "Beta Coding"
            assert (ws_two_dir / ".noirch" / "workspace.yaml").is_file()

            switched = cast(dict[str, object], ws.receive_json())
            assert switched["type"] == "workspace_switched"
            payload = cast(dict[str, object], switched["payload"])
            assert payload["workspace"] == "Beta Coding"

        # Health and workspace endpoints reflect the newly active workspace dynamically.
        assert http.get("/api/health", headers=_auth()).json()["workspace"] == "Beta Coding"
        assert http.get("/api/workspace", headers=_auth()).json()["lead_agent_id"] == "architect"

        # Re-initializing an existing workspace returns 409.
        dup_resp = http.post(
            "/api/workspaces/init",
            headers=_auth(),
            json={"path": str(ws_two_dir), "name": "Beta Again"},
        )
        assert dup_resp.status_code == 409

        # Opening an invalid folder returns 400 and preserves the current workspace.
        bad_open = http.post(
            "/api/workspaces/open",
            headers=_auth(),
            json={"path": str(empty_dir)},
        )
        assert bad_open.status_code == 400
        assert http.get("/api/health", headers=_auth()).json()["workspace"] == "Beta Coding"

        # Open Alpha Project again and verify recent list ordering.
        reopen = http.post(
            "/api/workspaces/open",
            headers=_auth(),
            json={"path": str(ws_one_dir)},
        )
        assert reopen.status_code == 200
        assert reopen.json()["name"] == "Alpha Project"

        recent = cast(
            list[dict[str, object]],
            http.get("/api/workspaces/recent", headers=_auth()).json(),
        )
        assert [item["name"] for item in recent] == ["Alpha Project", "Beta Coding"]
