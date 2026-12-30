"""Tests for v1.3 server polish: path normalization, git info, and channel titles."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import cast

import httpx
from fastapi.testclient import TestClient

from noirch.adapters.fake import FakeWorkerAdapter
from noirch.domain.models import AgentSpec, AuthorKind, Message, WorkspaceLimits
from noirch.server.app import create_app
from noirch.server.security import ServerConfig
from noirch.server.service import (
    clean_display_path,
    derive_channel_title,
    detect_git_info,
)
from noirch.workspace.loader import WorkspaceConfig

TEST_TOKEN = "test-noirch-v13-polish-token"


def _auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TEST_TOKEN}"}


def _http(client: TestClient) -> httpx.Client:
    return cast(httpx.Client, cast(object, client))


def _make_workspace(root_dir: Path) -> WorkspaceConfig:
    root_dir.mkdir(parents=True, exist_ok=True)
    return WorkspaceConfig(
        root_dir=root_dir.resolve(),
        name="polish-demo",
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
        ),
    )


def test_clean_display_path_strips_windows_verbatim_prefix() -> None:
    assert clean_display_path(r"\\?\D:\Rakha\demo") == r"D:\Rakha\demo"
    assert clean_display_path(r"\\?\UNC\server\share\repo") == r"\\server\share\repo"
    assert clean_display_path(r"D:\Rakha\demo") == r"D:\Rakha\demo"


def test_detect_git_info_handles_non_git_branch_worktree_and_detached(tmp_path: Path) -> None:
    plain_dir = tmp_path / "kuliah"
    plain_dir.mkdir()
    assert detect_git_info(plain_dir) == (False, None)

    git_repo = tmp_path / "repo"
    (git_repo / ".git").mkdir(parents=True)
    (git_repo / ".git" / "HEAD").write_text("ref: refs/heads/feat/v1.3\n", encoding="utf-8")
    assert detect_git_info(git_repo) == (True, "feat/v1.3")

    detached_repo = tmp_path / "detached"
    (detached_repo / ".git").mkdir(parents=True)
    (detached_repo / ".git" / "HEAD").write_text(
        "0123456789abcdef0123456789abcdef01234567\n",
        encoding="utf-8",
    )
    assert detect_git_info(detached_repo) == (True, "0123456")

    worktree_gitdir = tmp_path / "wt-gitdir"
    worktree_gitdir.mkdir()
    (worktree_gitdir / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    wt_repo = tmp_path / "worktree"
    wt_repo.mkdir()
    (wt_repo / ".git").write_text(f"gitdir: {worktree_gitdir}\n", encoding="utf-8")
    assert detect_git_info(wt_repo) == (True, "main")


def test_derive_channel_title_strips_leading_mention_and_truncates() -> None:
    msgs = [
        Message(
            id="m1",
            channel_id="ch-1",
            task_id="t1",
            author_kind=AuthorKind.HUMAN,
            author_id="human",
            reply_to_id=None,
            content="@strategist   Refactor\nSQLite   store   safely",
            command_id=None,
            created_at="2026-12-30T00:00:00Z",
        )
    ]
    assert derive_channel_title(msgs) == "Refactor SQLite store safely"

    long_msgs = [
        Message(
            id="m2",
            channel_id="ch-2",
            task_id="t2",
            author_kind=AuthorKind.HUMAN,
            author_id="human",
            reply_to_id=None,
            content="A" * 80,
            command_id=None,
            created_at="2026-12-30T00:00:00Z",
        )
    ]
    title = derive_channel_title(long_msgs)
    assert title is not None
    assert title.endswith("…")
    assert len(title) <= 64
    assert derive_channel_title([]) is None


def test_api_exposes_git_info_and_channel_title(tmp_path: Path) -> None:
    ws_dir = tmp_path / "ws"
    ws = _make_workspace(ws_dir)
    (ws_dir / ".git").mkdir(parents=True)
    (ws_dir / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")

    adapter = FakeWorkerAdapter(
        responses=[
            json.dumps(
                {
                    "action": "final",
                    "target": None,
                    "summary": "Done.",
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
        ws_resp = http.get("/api/workspace", headers=_auth_headers())
        assert ws_resp.status_code == 200
        ws_data = cast(dict[str, object], ws_resp.json())
        assert ws_data["is_git_repo"] is True
        assert ws_data["git_branch"] == "main"
        assert not str(ws_data["root_dir"]).startswith("\\\\?\\")

        created = http.post(
            "/api/tasks",
            headers=_auth_headers(),
            json={"request": "@strategist Susun draf Bab 3 laporan firewall"},
        )
        assert created.status_code == 201

        deadline = time.monotonic() + 3.0
        title: object = None
        while time.monotonic() < deadline:
            ch_resp = http.get("/api/channels", headers=_auth_headers())
            assert ch_resp.status_code == 200
            channels = cast(list[dict[str, object]], ch_resp.json())
            if channels and channels[0].get("title"):
                title = channels[0]["title"]
                break
            time.sleep(0.05)

        assert title == "Susun draf Bab 3 laporan firewall"
