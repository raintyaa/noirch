"""Integration tests for project files/git endpoints, channel events, and HTTP tool approvals."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import cast

import httpx
from fastapi.testclient import TestClient

from noirch.adapters.fake import FakeWorkerAdapter
from noirch.server.app import create_app
from noirch.server.security import ServerConfig
from noirch.workspace import RecentWorkspacesStore, init_workspace

TOKEN = "slice-f-server-token-0123456789abcdef"


def _http(client: TestClient) -> httpx.Client:
    return cast(httpx.Client, cast(object, client))


def _auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


def test_harness_files_git_settings_and_live_tool_approval(tmp_path: Path) -> None:
    ws_dir = tmp_path / "proj"
    ws = init_workspace(ws_dir, name="Harness API", template="coding", layout="hidden")
    (ws_dir / "src").mkdir()
    app_file = ws_dir / "src" / "main.py"
    app_file.write_text("STATUS = 'draft'\n", encoding="utf-8")

    steps = [
        json.dumps(
            {
                "reply": "Updating STATUS to ready.",
                "action": "tool",
                "target": None,
                "artifacts": [],
                "tool_calls": [
                    {
                        "tool": "edit_file",
                        "args": {
                            "path": "src/main.py",
                            "target": "STATUS = 'draft'",
                            "replacement": "STATUS = 'ready'",
                        },
                    }
                ],
            }
        ),
        json.dumps({"reply": "Done.", "action": "final", "target": None, "artifacts": []}),
    ]
    adapter = FakeWorkerAdapter(responses=steps)
    app = create_app(
        workspace=ws,
        server_config=ServerConfig(host="127.0.0.1", port=8765, token=TOKEN, token_from_env=True),
        adapter=adapter,
        recent_store=RecentWorkspacesStore(tmp_path / "recent.json"),
    )

    with TestClient(app) as client:
        http = _http(client)

        # Browse files and read file content.
        files_resp = http.get("/api/workspace/files?path=src", headers=_auth())
        assert files_resp.status_code == 200
        assert any(e["name"] == "main.py" for e in files_resp.json()["entries"])

        file_resp = http.get("/api/workspace/file?path=src/main.py", headers=_auth())
        assert file_resp.status_code == 200
        assert "STATUS = 'draft'" in file_resp.json()["content"]

        # Traversal blocked.
        assert (
            http.get("/api/workspace/file?path=../secret.txt", headers=_auth()).status_code == 400
        )

        # Git endpoint handles non-repo cleanly without 500.
        assert http.get("/api/workspace/git", headers=_auth()).status_code == 200

        # Update tools permissions via API.
        upd = http.put(
            "/api/workspace/settings",
            headers=_auth(),
            json={"tools_shell_exec": "deny", "max_tool_steps_per_turn": 16},
        )
        assert upd.status_code == 200
        assert upd.json()["tools"]["shell_exec"] == "deny"
        assert upd.json()["tools"]["max_tool_steps_per_turn"] == 16

        # Live TOOL_EXEC approval with unified diff over HTTP.
        created = http.post(
            "/api/tasks",
            headers=_auth(),
            json={"request": "Mark status ready"},
        )
        assert created.status_code == 201
        ch_id = created.json()["channel_id"]

        deadline = time.time() + 3.0
        pending: list[dict[str, object]] = []
        while time.time() < deadline:
            pending = cast(
                list[dict[str, object]],
                http.get(f"/api/approvals/pending?channel_id={ch_id}", headers=_auth()).json(),
            )
            if pending:
                break
            time.sleep(0.05)
        assert pending and pending[0]["action_kind"] == "tool_exec"
        payload = cast(dict[str, object], pending[0]["payload"])
        assert "+STATUS = 'ready'" in str(payload["diff"])
        assert "STATUS = 'draft'" in app_file.read_text(encoding="utf-8")

        # Approve tool_exec -> file updates on disk.
        apr_id = str(pending[0]["id"])
        assert (
            http.post(
                f"/api/approvals/{apr_id}/respond",
                headers=_auth(),
                json={"choice": "approve"},
            ).status_code
            == 200
        )
        deadline = time.time() + 3.0
        while "ready" not in app_file.read_text(encoding="utf-8") and time.time() < deadline:
            time.sleep(0.05)
        assert app_file.read_text(encoding="utf-8") == "STATUS = 'ready'\n"

        # Events endpoint exposes durable tool audit trail.
        events = cast(
            list[dict[str, object]],
            http.get(f"/api/channels/{ch_id}/events", headers=_auth()).json(),
        )
        event_types = {str(e["type"]) for e in events}
        assert "tool_call_requested" in event_types
        assert "tool_call_approved" in event_types
        assert "tool_call_executed" in event_types
