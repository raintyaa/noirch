"""Host-level registry tracking recently opened Noirch workspaces."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from noirch.workspace.loader import WorkspaceConfig, find_workspace_config_path

MAX_RECENT_WORKSPACES = 15


@dataclass(frozen=True)
class RecentWorkspaceEntry:
    """Single recent project entry returned to desktop and API clients."""

    name: str
    path: str
    last_opened_at: str
    exists: bool


def noirch_home_dir() -> Path:
    """Resolve host-level Noirch data dir (NOIRCH_HOME, LOCALAPPDATA/noirch, or ~/.noirch)."""
    noirch_home = os.environ.get("NOIRCH_HOME", "").strip()
    if noirch_home:
        return Path(noirch_home).expanduser().resolve()

    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app_data:
            return (Path(local_app_data).resolve() / "noirch").resolve()

    return (Path.home() / ".noirch").resolve()


def default_recent_store_path() -> Path:
    """Resolve the host-level JSON registry path without writing inside any project."""
    return noirch_home_dir() / "recent_workspaces.json"


def _normalize_key(raw_path: str) -> str:
    resolved = str(Path(raw_path).expanduser().resolve())
    return os.path.normcase(resolved)


class RecentWorkspacesStore:
    """Durable, atomic JSON store for recently opened Noirch workspaces."""

    def __init__(self, store_path: Path | None = None) -> None:
        self._path = store_path.resolve() if store_path is not None else default_recent_store_path()

    @property
    def path(self) -> Path:
        return self._path

    def _read_raw(self) -> list[dict[str, str]]:
        if not self._path.is_file():
            return []
        try:
            parsed: object = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            return []
        if not isinstance(parsed, list):
            return []

        items: list[dict[str, str]] = []
        for entry in cast(list[object], parsed):
            if not isinstance(entry, dict):
                continue
            entry_dict = cast(dict[object, object], entry)
            name = entry_dict.get("name")
            raw_path = entry_dict.get("path")
            opened = entry_dict.get("last_opened_at")
            if isinstance(name, str) and isinstance(raw_path, str) and isinstance(opened, str):
                items.append({"name": name, "path": raw_path, "last_opened_at": opened})
        return items

    def _write_raw(self, entries: list[dict[str, str]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=self._path.parent, prefix=".recent-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                json.dump(entries, handle, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, self._path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

    def list_recent(self) -> list[RecentWorkspaceEntry]:
        results: list[RecentWorkspaceEntry] = []
        for item in self._read_raw():
            candidate = Path(item["path"])
            exists = candidate.is_dir() and find_workspace_config_path(candidate) is not None
            results.append(
                RecentWorkspaceEntry(
                    name=item["name"],
                    path=item["path"],
                    last_opened_at=item["last_opened_at"],
                    exists=exists,
                )
            )
        return results

    def record(self, workspace: WorkspaceConfig) -> list[RecentWorkspaceEntry]:
        resolved_path = str(workspace.root_dir.resolve())
        target_key = _normalize_key(resolved_path)
        now = datetime.now(UTC).isoformat()

        updated: list[dict[str, str]] = [
            {
                "name": workspace.name,
                "path": resolved_path,
                "last_opened_at": now,
            }
        ]
        for item in self._read_raw():
            if _normalize_key(item["path"]) == target_key:
                continue
            updated.append(item)
            if len(updated) >= MAX_RECENT_WORKSPACES:
                break

        self._write_raw(updated)
        return self.list_recent()

    def remove(self, raw_path: str) -> list[RecentWorkspaceEntry]:
        target_key = _normalize_key(raw_path)
        filtered = [item for item in self._read_raw() if _normalize_key(item["path"]) != target_key]
        self._write_raw(filtered)
        return self.list_recent()
