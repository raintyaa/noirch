"""Integration tests for the built-in No Project scratchpad workspace."""

from __future__ import annotations

import io
import json
import time
from pathlib import Path
from typing import cast

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from noirch.adapters.fake import FakeWorkerAdapter
from noirch.cli import main
from noirch.server.app import create_app
from noirch.server.security import ServerConfig
from noirch.server.service import OrchestratorService
from noirch.workspace import (
    SCRATCH_WORKSPACE_NAME,
    RecentWorkspacesStore,
    ensure_scratch_workspace,
    init_workspace,
    is_scratch_workspace,
    noirch_home_dir,
    scratch_workspace_dir,
)

TEST_TOKEN = "scratch-test-token-0123456789abcdef0123456789abcdef"


def _auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TEST_TOKEN}"}


def _http(client: TestClient) -> httpx.Client:
    return cast(httpx.Client, cast(object, client))


def test_ensure_scratch_workspace_creates_hidden_config_and_outputs() -> None:
    ws = ensure_scratch_workspace()

    expected_root = scratch_workspace_dir()
    assert expected_root == (noirch_home_dir() / "scratch").resolve()
    assert ws.root_dir == expected_root
    assert ws.name == SCRATCH_WORKSPACE_NAME
    assert (expected_root / ".noirch" / "workspace.yaml").is_file()
    assert (expected_root / "outputs").is_dir()
    assert is_scratch_workspace(ws.root_dir) is True
    assert is_scratch_workspace(str(ws.root_dir).upper()) is True

    # Idempotent reload preserves the workspace.
    reloaded = ensure_scratch_workspace()
    assert reloaded.root_dir == ws.root_dir
    assert reloaded.name == SCRATCH_WORKSPACE_NAME


def test_cli_serve_without_workspace_defaults_to_scratchpad() -> None:
    captured_app: list[FastAPI] = []

    def fake_runner(app: FastAPI, _server_config: ServerConfig) -> None:
        captured_app.append(app)

    out = io.StringIO()
    err = io.StringIO()
    code = main(
        ["serve", "--port", "8798", "--skip-model-check"],
        environ={"NOIRCH_SERVER_TOKEN": TEST_TOKEN},
        adapter_factory=lambda _h, _w: FakeWorkerAdapter(),
        serve_runner=fake_runner,
        stdout=out,
        stderr=err,
    )

    assert code == 0, err.getvalue()
    assert "NOIRCH_READY url=http://127.0.0.1:8798" in out.getvalue()
    assert len(captured_app) == 1
    service = cast(OrchestratorService, captured_app[0].state.service)
    assert is_scratch_workspace(service.workspace.root_dir) is True


def test_switch_to_scratch_workspace_hides_from_recent_and_stores_artifacts(
    tmp_path: Path,
) -> None:
    project_ws = init_workspace(tmp_path / "real-project", name="Real Project", template="coding")
    recent_store = RecentWorkspacesStore(tmp_path / "recent.json")
    adapter = FakeWorkerAdapter(
        responses=[
            json.dumps(
                {
                    "reply": "Prepared scratch note.",
                    "action": "final",
                    "target": None,
                    "artifacts": [
                        {
                            "name": "note.md",
                            "content": "# Scratch Note\nSaved under NOIRCH_HOME.\n",
                        }
                    ],
                }
            )
        ]
    )
    app = create_app(
        workspace=project_ws,
        server_config=ServerConfig(host="127.0.0.1", port=8765, token=TEST_TOKEN),
        adapter=adapter,
        recent_store=recent_store,
    )

    with TestClient(app) as raw_client:
        http = _http(raw_client)

        # Initially in real project.
        ws_initial = http.get("/api/workspace", headers=_auth_headers())
        assert ws_initial.status_code == 200
        initial_body = cast(dict[str, object], ws_initial.json())
        assert initial_body["is_scratch"] is False

        # Switch to No Project scratchpad.
        switched = http.post("/api/workspaces/scratch", headers=_auth_headers())
        assert switched.status_code == 200
        body = cast(dict[str, object], switched.json())
        assert body["is_scratch"] is True
        assert body["name"] == SCRATCH_WORKSPACE_NAME
        expected_outputs = (scratch_workspace_dir() / "outputs").resolve()
        assert Path(str(body["outputs_dir"])).resolve() == expected_outputs

        # Scratchpad must NOT appear in recent projects list.
        recent = http.get("/api/workspaces/recent", headers=_auth_headers())
        assert recent.status_code == 200
        recent_items = cast(list[dict[str, object]], recent.json())
        recent_paths = [Path(str(item["path"])).resolve() for item in recent_items]
        assert scratch_workspace_dir() not in recent_paths
        assert project_ws.root_dir in recent_paths

        # Create a run, approve finalize, and verify artifact lives under scratch/outputs/<task>.
        created = http.post(
            "/api/tasks",
            headers=_auth_headers(),
            json={"request": "Draft a quick scratch note."},
        )
        assert created.status_code == 201
        created_body = cast(dict[str, object], created.json())
        channel_id = str(created_body["channel_id"])
        task_id = str(created_body["root_task_id"])

        approval_id: str | None = None
        for _ in range(40):
            pending_resp = http.get(
                f"/api/approvals/pending?channel_id={channel_id}",
                headers=_auth_headers(),
            )
            pending = cast(list[dict[str, object]], pending_resp.json())
            if pending:
                approval_id = str(pending[0]["id"])
                break
            time.sleep(0.05)

        assert approval_id is not None
        resp = http.post(
            f"/api/approvals/{approval_id}/respond",
            headers=_auth_headers(),
            json={"choice": "approve"},
        )
        assert resp.status_code == 200

        saved_path = expected_outputs / task_id / "note.md"
        for _ in range(40):
            if saved_path.is_file():
                break
            time.sleep(0.05)

        assert saved_path.is_file()
        artifact_resp = http.get(
            f"/api/tasks/{task_id}/artifacts/note.md",
            headers=_auth_headers(),
        )
        assert artifact_resp.status_code == 200
        artifact_body = cast(dict[str, object], artifact_resp.json())
        assert "Saved under NOIRCH_HOME." in str(artifact_body["content"])
