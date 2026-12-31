"""Integration tests for ask_human, token usage tracking, and intact rules/skills library."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import cast

import httpx
from fastapi.testclient import TestClient

from noirch.adapters.base import TokenUsage, TurnResult
from noirch.adapters.fake import FakeWorkerAdapter
from noirch.domain.models import ContextPacket
from noirch.server.app import create_app
from noirch.server.security import ServerConfig
from noirch.tools.executor import ToolExecutor
from noirch.workspace import (
    init_workspace,
    library_root_dir,
    list_library_items,
    resolve_active_library_docs,
    sync_library_from_antigravity,
)

TEST_TOKEN = "organic-library-test-token-0123456789abcdef012345"


def _auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TEST_TOKEN}"}


def _http(client: TestClient) -> httpx.Client:
    return cast(httpx.Client, cast(object, client))


def test_sync_library_skips_denylist_preserves_intact_content_and_read_skill(
    tmp_path: Path,
) -> None:
    fake_cfg = tmp_path / "antigravity-config"
    (fake_cfg / "rules").mkdir(parents=True)
    (fake_cfg / "skills" / "caveman").mkdir(parents=True)
    (fake_cfg / "skills" / "using-superpowers").mkdir(parents=True)
    (fake_cfg / "plugins" / "antigravity-animation-skills" / "skills" / "captions").mkdir(
        parents=True
    )

    intact_rule = "# No AI Slop\n\nKeep Indonesian natural and keep *latency* verbatim.\n" * 4
    (fake_cfg / "rules" / "no-ai-slop.md").write_text(intact_rule, encoding="utf-8")
    (fake_cfg / "rules" / "claude-opus-5.5.md").write_text("LEAKED PROMPT", encoding="utf-8")
    (fake_cfg / "rules" / "flashmind.md").write_text("MCP ONLY", encoding="utf-8")

    intact_skill = (
        "---\nname: caveman\ndescription: Save output tokens.\n---\n\nFull body intact.\n"
    )
    (fake_cfg / "skills" / "caveman" / "SKILL.md").write_text(intact_skill, encoding="utf-8")
    (fake_cfg / "skills" / "using-superpowers" / "SKILL.md").write_text("SKIP ME", encoding="utf-8")
    (
        fake_cfg / "plugins" / "antigravity-animation-skills" / "skills" / "captions" / "SKILL.md"
    ).write_text(
        "---\nname: captions\ndescription: Video captions.\n---\n\nBody.", encoding="utf-8"
    )

    rules_count, skills_count = sync_library_from_antigravity(fake_cfg)
    assert rules_count == 1
    assert skills_count == 2

    lib_root = library_root_dir()
    assert not (lib_root / "rules" / "claude-opus-5.5.md").exists()
    assert not (lib_root / "rules" / "flashmind.md").exists()
    assert not (lib_root / "skills" / "using-superpowers").exists()
    assert (lib_root / "rules" / "no-ai-slop.md").read_text(encoding="utf-8") == intact_rule
    assert (lib_root / "skills" / "caveman" / "SKILL.md").read_text(
        encoding="utf-8"
    ) == intact_skill

    ws = init_workspace(tmp_path / "ws", name="lib-demo", template="general")
    rules, skills = list_library_items(ws.root_dir)
    assert any(r.id == "no-ai-slop" for r in rules)
    assert any(r.id == "builtin:natural-team" for r in rules)
    assert {s.id for s in skills} == {"caveman", "captions"}

    active_rules, active_skills, available = resolve_active_library_docs(
        ws.root_dir,
        ["builtin:natural-team", "no-ai-slop"],
        ["caveman"],
    )
    assert [r.id for r in active_rules] == ["builtin:natural-team", "no-ai-slop"]
    assert active_rules[1].content == intact_rule
    assert [s.id for s in active_skills] == ["caveman"]
    assert active_skills[0].content == intact_skill
    assert [s.id for s in available] == ["captions"]

    # Read unchecked skill via read_skill tool.
    from noirch.domain.output import ToolCallOutput

    executor = ToolExecutor(ws.root_dir, ws.tools)
    import asyncio

    res = asyncio.run(
        executor.execute(ToolCallOutput(tool="read_skill", args={"name": "captions"}))
    )
    assert res.ok is True
    assert "Video captions." in res.output


def test_ask_human_resumes_after_answer_and_tracks_token_usage(tmp_path: Path) -> None:
    ws = init_workspace(tmp_path / "ws", name="debate-demo", template="general")
    # Put a custom intact skill inside workspace/.noirch/skills/
    skill_dir = ws.root_dir / ".noirch" / "skills" / "demo-skill"
    skill_dir.mkdir(parents=True)
    skill_text = "---\nname: demo-skill\ndescription: Demo intact skill.\n---\n\nMAGIC_SENTINEL_123"
    (skill_dir / "SKILL.md").write_text(skill_text, encoding="utf-8")

    captured_packets: list[ContextPacket] = []

    class _CapturingAdapter(FakeWorkerAdapter):
        async def run_turn(self, packet: ContextPacket, cancel_event: object) -> TurnResult:
            captured_packets.append(packet)
            if len(captured_packets) == 1:
                return TurnResult.success(
                    json.dumps(
                        {
                            "reply": "Arah visualnya mau gelap minimalis atau cerah edukatif?",
                            "action": "ask_human",
                            "target": None,
                            "artifacts": [],
                        }
                    ),
                    usage=TokenUsage(prompt_tokens=1200, completion_tokens=180, total_tokens=1380),
                )
            return TurnResult.success(
                json.dumps(
                    {
                        "reply": "Siap, lanjut pakai gaya gelap minimalis sesuai jawabanmu.",
                        "action": "final",
                        "target": None,
                        "artifacts": [],
                    }
                ),
                usage=TokenUsage(prompt_tokens=1500, completion_tokens=220, total_tokens=1720),
            )

    adapter = _CapturingAdapter()
    app = create_app(
        workspace=ws,
        server_config=ServerConfig(host="127.0.0.1", port=8765, token=TEST_TOKEN),
        adapter=adapter,
    )

    with TestClient(app) as raw_client:
        http = _http(raw_client)

        lib_resp = http.get("/api/workspace/library", headers=_auth_headers())
        assert lib_resp.status_code == 200
        lib_skills = cast(
            list[dict[str, object]], cast(dict[str, object], lib_resp.json())["skills"]
        )
        assert any(s["id"] == "demo-skill" for s in lib_skills)

        created = http.post(
            "/api/tasks",
            headers=_auth_headers(),
            json={
                "request": "Buat konsep video DNS.",
                "active_rules": ["builtin:natural-team", "builtin:token-saver"],
                "active_skills": ["demo-skill"],
            },
        )
        assert created.status_code == 201
        channel_id = str(cast(dict[str, object], created.json())["channel_id"])

        # Wait for ask_human question gate.
        question_id: str | None = None
        for _ in range(40):
            pending_resp = http.get(
                f"/api/approvals/pending?channel_id={channel_id}",
                headers=_auth_headers(),
            )
            pending = cast(list[dict[str, object]], pending_resp.json())
            if pending and pending[0]["action_kind"] == "ask_human":
                question_id = str(pending[0]["id"])
                break
            time.sleep(0.05)

        assert question_id is not None
        assert "MAGIC_SENTINEL_123" in captured_packets[0].system_prompt

        # Answer the question -> team resumes and proposes final.
        ans = http.post(
            f"/api/approvals/{question_id}/respond",
            headers=_auth_headers(),
            json={"choice": "approve", "feedback": "Gelap minimalis saja."},
        )
        assert ans.status_code == 200

        finalize_id: str | None = None
        for _ in range(40):
            pending_resp = http.get(
                f"/api/approvals/pending?channel_id={channel_id}",
                headers=_auth_headers(),
            )
            pending = cast(list[dict[str, object]], pending_resp.json())
            if pending and pending[0]["action_kind"] == "finalize":
                finalize_id = str(pending[0]["id"])
                break
            time.sleep(0.05)

        assert finalize_id is not None
        assert "Gelap minimalis saja." in captured_packets[1].user_prompt

        usage_resp = http.get(f"/api/channels/{channel_id}/usage", headers=_auth_headers())
        assert usage_resp.status_code == 200
        usage = cast(dict[str, object], usage_resp.json())
        assert usage["total_turns"] == 2
        assert usage["prompt_tokens"] == 2700
        assert usage["completion_tokens"] == 400
        assert usage["total_tokens"] == 3100
        assert usage["has_estimated"] is False
        models = cast(list[dict[str, object]], usage["models"])
        assert len(models) == 1
        assert models[0]["model"] == "ag/gemini-4-neon-high"
        assert models[0]["total_tokens"] == 3100
