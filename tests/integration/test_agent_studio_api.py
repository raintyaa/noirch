"""Integration tests for /api/models, agent/settings CRUD, and per-task model_override."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import cast

import httpx
from fastapi.testclient import TestClient

from noirch.adapters.fake import FakeWorkerAdapter
from noirch.adapters.router_api import RouterCatalogError
from noirch.server.app import create_app
from noirch.server.security import ServerConfig
from noirch.workspace import RecentWorkspacesStore, init_workspace

TOKEN = "slice-e-test-token-0123456789abcdef"


def _http(client: TestClient) -> httpx.Client:
    return cast(httpx.Client, cast(object, client))


def _auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


class _FailingModelsAdapter(FakeWorkerAdapter):
    async def list_models(self) -> set[str] | None:
        raise RouterCatalogError("Router unreachable")


def test_models_catalog_and_agent_studio_crud(tmp_path: Path) -> None:
    ws = init_workspace(tmp_path / "studio", name="Studio App", template="coding", layout="hidden")
    final_json = json.dumps({"reply": "Done.", "action": "final", "target": None, "artifacts": []})
    adapter = FakeWorkerAdapter(
        responses=[final_json],
        available_models={"ag/gemini-4-neon-high", "ag/claude-sonnet-5-5", "cx/gpt-6-luna"},
    )
    app = create_app(
        workspace=ws,
        server_config=ServerConfig(host="127.0.0.1", port=8765, token=TOKEN, token_from_env=True),
        adapter=adapter,
        recent_store=RecentWorkspacesStore(tmp_path / "recent.json"),
    )

    with TestClient(app) as client:
        http = _http(client)

        # Auth enforced.
        assert http.get("/api/models").status_code == 401
        assert http.put("/api/workspace/settings", json={"name": "Nope"}).status_code == 401

        # Sorted live model catalog.
        models_resp = http.get("/api/models", headers=_auth())
        assert models_resp.status_code == 200
        assert models_resp.json()["models"] == [
            "ag/claude-sonnet-5-5",
            "ag/gemini-4-neon-high",
            "cx/gpt-6-luna",
        ]

        # Create agent.
        create_resp = http.post(
            "/api/workspace/agents",
            headers=_auth(),
            json={
                "id": "coder",
                "name": "Coder",
                "role": "Implements focused edits",
                "model": "cx/gpt-6-luna",
                "system_prompt": "Write clean code.",
            },
        )
        assert create_resp.status_code == 201
        assert any(a["id"] == "coder" for a in create_resp.json()["agents"])

        # Duplicate ID returns 409.
        dup_resp = http.post(
            "/api/workspace/agents",
            headers=_auth(),
            json={
                "id": "coder",
                "name": "Coder 2",
                "role": "Dup",
                "model": "cx/gpt-6-luna",
                "system_prompt": "dup",
            },
        )
        assert dup_resp.status_code == 409

        # Partial update changes model while preserving prompt.
        patch_resp = http.put(
            "/api/workspace/agents/coder",
            headers=_auth(),
            json={"model": "ag/claude-sonnet-5-5"},
        )
        assert patch_resp.status_code == 200
        detail_resp = http.get("/api/workspace/agents/coder", headers=_auth())
        assert detail_resp.status_code == 200
        assert detail_resp.json()["model"] == "ag/claude-sonnet-5-5"
        assert detail_resp.json()["system_prompt"] == "Write clean code."

        # Cannot delete lead agent.
        assert http.delete("/api/workspace/agents/architect", headers=_auth()).status_code == 400

        # Delete non-lead agent.
        del_resp = http.delete("/api/workspace/agents/coder", headers=_auth())
        assert del_resp.status_code == 200
        assert all(a["id"] != "coder" for a in del_resp.json()["agents"])

        # Update workspace settings.
        settings_resp = http.put(
            "/api/workspace/settings",
            headers=_auth(),
            json={
                "name": "Studio Renamed",
                "lead_agent_id": "reviewer",
                "approval_on": ["finalize", "handoff"],
                "max_turns_per_task": 10,
            },
        )
        assert settings_resp.status_code == 200
        assert settings_resp.json()["name"] == "Studio Renamed"
        assert settings_resp.json()["lead_agent_id"] == "reviewer"
        assert settings_resp.json()["max_turns_per_task"] == 10

        # Per-task model_override persists and reaches adapter.
        task_resp = http.post(
            "/api/tasks",
            headers=_auth(),
            json={"request": "Run quick check", "model_override": "cx/gpt-6-luna"},
        )
        assert task_resp.status_code == 201
        ch_id = task_resp.json()["channel_id"]
        deadline = time.time() + 3.0
        while not adapter.recorded_packets and time.time() < deadline:
            time.sleep(0.05)
        assert adapter.recorded_packets
        assert adapter.recorded_packets[0].model == "cx/gpt-6-luna"

        tasks_list = cast(
            list[dict[str, object]],
            http.get(f"/api/tasks?channel_id={ch_id}", headers=_auth()).json(),
        )
        assert tasks_list[0]["model_override"] == "cx/gpt-6-luna"


def test_models_catalog_handles_router_error_gracefully(tmp_path: Path) -> None:
    ws = init_workspace(tmp_path / "offline", name="Offline WS", template="coding")
    app = create_app(
        workspace=ws,
        server_config=ServerConfig(host="127.0.0.1", port=8765, token=TOKEN, token_from_env=True),
        adapter=_FailingModelsAdapter(),
        recent_store=RecentWorkspacesStore(tmp_path / "recent.json"),
    )
    with TestClient(app) as client:
        resp = _http(client).get("/api/models", headers=_auth())
        assert resp.status_code == 200
        assert resp.json() == {"models": [], "error": "Router unreachable"}
