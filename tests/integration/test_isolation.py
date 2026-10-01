"""Integration tests for confined task output isolation writing."""

from __future__ import annotations

from pathlib import Path

import pytest

from noirch.domain.models import ArtifactProposal
from noirch.workspace.isolation import (
    IsolationError,
    task_output_dir,
    write_approved_artifacts,
)


def test_write_multiple_approved_artifacts_and_empty_list(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()

    assert write_approved_artifacts(ws, "task-001", []) == []
    assert not (ws / "outputs").exists()

    written = write_approved_artifacts(
        ws,
        "task-001",
        [
            ArtifactProposal(name="plan.md", content="# Plan\nReady.\n"),
            ArtifactProposal(name="notes.txt", content="Line 1\nLine 2"),
        ],
    )
    out_dir = task_output_dir(ws, "task-001")
    assert written == [out_dir / "plan.md", out_dir / "notes.txt"]
    assert (out_dir / "plan.md").read_text(encoding="utf-8") == "# Plan\nReady.\n"
    assert (out_dir / "notes.txt").read_text(encoding="utf-8") == "Line 1\nLine 2"


@pytest.mark.parametrize(
    "bad_task_id",
    ["", "..", ".", "../escape", "a/b", "a\\b", "C:bad", "bad space"],
)
def test_reject_unsafe_task_id(tmp_path: Path, bad_task_id: str) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    with pytest.raises(IsolationError, match="Unsafe task_id"):
        task_output_dir(ws, bad_task_id)


@pytest.mark.parametrize(
    "bad_name",
    ["", "   ", " lead.md", "../evil.md", "sub/a.md", "sub\\a.md", "a..b.md", ".", "..", "C:x.md"],
)
def test_reject_unsafe_artifact_names_without_partial_writes(
    tmp_path: Path,
    bad_name: str,
) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    with pytest.raises(IsolationError, match="Artifact filename"):
        write_approved_artifacts(
            ws,
            "task-002",
            [
                ArtifactProposal(name="good.md", content="ok"),
                ArtifactProposal(name=bad_name, content="bad"),
            ],
        )
    assert not (ws / "outputs" / "task-002").exists()


def test_reject_duplicate_artifact_filenames_case_insensitive(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    with pytest.raises(IsolationError, match="Duplicate artifact filename"):
        write_approved_artifacts(
            ws,
            "task-003",
            [
                ArtifactProposal(name="Plan.md", content="v1"),
                ArtifactProposal(name="plan.md", content="v2"),
            ],
        )
    assert not (ws / "outputs" / "task-003").exists()
