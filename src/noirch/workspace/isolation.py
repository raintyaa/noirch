"""Confined artifact writer for approved task outputs under `<workspace>/outputs/<task-id>/`."""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Sequence
from pathlib import Path

from noirch.domain.models import ArtifactProposal

_TASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class IsolationError(ValueError):
    """Raised when a task ID or artifact destination violates folder isolation."""


def validate_task_id(task_id: str) -> str:
    """Validate that `task_id` is safe as a single directory name."""
    if not task_id or not _TASK_ID_RE.match(task_id) or ".." in task_id:
        raise IsolationError(f"Unsafe task_id for output isolation: '{task_id}'.")
    return task_id


def validate_artifact_filename(name: str) -> str:
    """Validate that an artifact name is a plain filename with no traversal."""
    if not name or not name.strip():
        raise IsolationError("Artifact filename must not be empty.")
    if name != name.strip():
        raise IsolationError(f"Artifact filename must not have outer whitespace: '{name}'.")
    if "/" in name or "\\" in name:
        raise IsolationError(f"Artifact filename must not contain path separators: '{name}'.")
    if name in {".", ".."} or ".." in name:
        raise IsolationError(f"Artifact filename must not contain traversal segments: '{name}'.")
    if ":" in name:
        raise IsolationError(f"Artifact filename must not contain ':': '{name}'.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        raise IsolationError(f"Artifact filename contains control characters: '{name}'.")
    return name


def task_output_dir(workspace_root: Path, task_id: str) -> Path:
    """Return the confined output directory `<workspace>/outputs/<task-id>/`."""
    safe_task_id = validate_task_id(task_id)
    ws_root = workspace_root.resolve()
    raw_outputs = ws_root / "outputs"
    if raw_outputs.is_symlink() and not raw_outputs.resolve().is_relative_to(ws_root):
        raise IsolationError("'outputs' symlink escapes workspace root.")

    out_root = raw_outputs.resolve()
    if not out_root.is_relative_to(ws_root):
        raise IsolationError("Output root escapes workspace root.")

    raw_target = out_root / safe_task_id
    if raw_target.is_symlink() and not raw_target.resolve().is_relative_to(out_root):
        raise IsolationError(f"Output directory symlink for '{safe_task_id}' escapes outputs root.")

    target_dir = raw_target.resolve()
    if not target_dir.is_relative_to(out_root):
        raise IsolationError(f"Output directory for '{safe_task_id}' escapes outputs root.")
    return target_dir


def write_approved_artifacts(
    workspace_root: Path,
    task_id: str,
    artifacts: Sequence[ArtifactProposal],
) -> list[Path]:
    """Atomically write approved artifacts strictly inside the task's output folder.

    Pre-validates all filenames and rejects duplicates before creating any
    directory or writing any file.
    """
    target_dir = task_output_dir(workspace_root, task_id)
    if not artifacts:
        return []

    validated_items: list[tuple[str, str]] = []
    seen_names: set[str] = set()
    for artifact in artifacts:
        safe_name = validate_artifact_filename(artifact.name)
        lowered = safe_name.lower()
        if lowered in seen_names:
            raise IsolationError(f"Duplicate artifact filename: '{safe_name}'.")
        seen_names.add(lowered)
        validated_items.append((safe_name, artifact.content))

    target_dir.mkdir(parents=True, exist_ok=True)

    written: list[Path] = []
    for safe_name, content in validated_items:
        dest = target_dir / safe_name
        if dest.is_symlink():
            raise IsolationError(f"Refusing to write through symlink: '{safe_name}'.")
        resolved_dest = dest.resolve()
        if not resolved_dest.is_relative_to(target_dir):
            raise IsolationError(f"Artifact destination escapes task output dir: '{safe_name}'.")

        fd, tmp_name = tempfile.mkstemp(prefix=".noirch-", suffix=".tmp", dir=str(target_dir))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(content)
            os.replace(tmp_path, resolved_dest)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise
        written.append(resolved_dest)

    return written
