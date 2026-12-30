"""Integration tests for built-in role preset templates and live activity events."""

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
from noirch.workspace import MAX_PROMPT_CHARS, init_workspace, list_role_presets

TEST_TOKEN = "role-presets-test-token-0123456789abcdef0123456789"


def _auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TEST_TOKEN}"}


def _http(client: TestClient) -> httpx.Client:
    return cast(httpx.Client, cast(object, client))


EXPECTED_PRESET_IDS = {
    "strategist",
    "critic",
    "pm",
    "architect",
    "coder",
    "reviewer",
    "qa",
    "security",
    "devops",
    "researcher",
    "data_analyst",
    "designer",
    "scriptwriter",
    "editor",
}


def test_builtin_role_presets_cover_expected_roles_and_limits() -> None:
    presets = list_role_presets()
    ids = {p.id for p in presets}

    assert len(presets) == 14
    assert ids == EXPECTED_PRESET_IDS
    for preset in presets:
        assert preset.name.strip()
        assert preset.category.strip()
        assert preset.role.strip()
        assert preset.summary.strip()
        assert 0 < len(preset.system_prompt) <= MAX_PROMPT_CHARS
        assert "JSON" in preset.system_prompt or "action" in preset.system_prompt


def test_role_presets_endpoint_and_agent_thinking_event(tmp_path: Path) -> None:
    ws = init_workspace(tmp_path / "ws", name="preset-demo", template="general")
    adapter = FakeWorkerAdapter(
        responses=[
            json.dumps(
                {
                    "reply": "Done drafting.",
                    "action": "final",
                    "target": None,
                    "artifacts": [],
                }
            )
        ]
    )
    app = create_app(
        workspace=ws,
        server_config=ServerConfig(host="127.0.0.1", port=8765, token=TEST_TOKEN),
        adapter=adapter,
    )

    with TestClient(app) as raw_client:
        http = _http(raw_client)

        presets_resp = http.get("/api/workspace/role-presets", headers=_auth_headers())
        assert presets_resp.status_code == 200
        presets_body = cast(list[dict[str, object]], presets_resp.json())
        assert {str(item["id"]) for item in presets_body} == EXPECTED_PRESET_IDS

        created = http.post(
            "/api/tasks",
            headers=_auth_headers(),
            json={"request": "Test thinking event emission."},
        )
        assert created.status_code == 201
        channel_id = str(cast(dict[str, object], created.json())["channel_id"])

        thinking_events: list[dict[str, object]] = []
        for _ in range(40):
            ev_resp = http.get(
                f"/api/channels/{channel_id}/events",
                headers=_auth_headers(),
            )
            assert ev_resp.status_code == 200
            events = cast(list[dict[str, object]], ev_resp.json())
            thinking_events = [ev for ev in events if ev["type"] == "agent_thinking"]
            if thinking_events:
                break
            time.sleep(0.05)

        assert len(thinking_events) >= 1
        payload = cast(dict[str, object], thinking_events[0]["payload"])
        assert payload["agent_id"] == "strategist"
        assert payload["reason"] == "turn"
        assert payload["turn"] == 1
