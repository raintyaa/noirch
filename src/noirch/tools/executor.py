"""Dispatcher bridging domain ToolCallOutput objects to sandboxed tool executors."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from noirch.domain.models import ToolCategory, ToolPermissions
from noirch.domain.output import ToolCallOutput
from noirch.domain.policy import TOOL_CATEGORIES
from noirch.tools.filesystem import (
    ToolExecResult,
    execute_delete_file,
    execute_edit_file,
    execute_write_file,
    find_files,
    grep_search,
    list_dir,
    preview_delete_file,
    preview_edit_file,
    preview_write_file,
    read_file,
)
from noirch.tools.sandbox import ToolExecutionError, ToolSecurityError
from noirch.tools.shell import run_git_diff, run_git_status, run_shell_command
from noirch.workspace.library import LibraryError, read_library_skill_full
from noirch.workspace.vision import VisionError, load_image_for_vision


@dataclass(frozen=True)
class ToolPreview:
    """Human-reviewable preview attached to `TOOL_EXEC` approval gates."""

    tool: str
    category: ToolCategory
    summary: str
    path: str | None = None
    diff: str | None = None
    command: str | None = None
    cwd: str | None = None


def _get_str(args: dict[str, object], key: str, *, default: str | None = None) -> str:
    val = args.get(key)
    if val is None:
        if default is not None:
            return default
        raise ToolExecutionError(f"Missing required string argument '{key}'.")
    if not isinstance(val, str):
        raise ToolExecutionError(f"Argument '{key}' must be a string.")
    return val


def _get_optional_str(args: dict[str, object], key: str) -> str | None:
    val = args.get(key)
    if val is None:
        return None
    if not isinstance(val, str):
        raise ToolExecutionError(f"Argument '{key}' must be a string.")
    return val


def _get_int(args: dict[str, object], key: str, *, default: int) -> int:
    val = args.get(key)
    if val is None:
        return default
    if isinstance(val, bool) or not isinstance(val, int):
        raise ToolExecutionError(f"Argument '{key}' must be an integer.")
    return val


def _get_bool(args: dict[str, object], key: str, *, default: bool) -> bool:
    val = args.get(key)
    if val is None:
        return default
    if not isinstance(val, bool):
        raise ToolExecutionError(f"Argument '{key}' must be a boolean.")
    return val


class ToolExecutor:
    """Executes validated tool calls strictly inside one workspace directory."""

    def __init__(
        self,
        workspace_root: Path,
        permissions: ToolPermissions,
        *,
        secrets: Sequence[str] = (),
    ) -> None:
        self._root = workspace_root.resolve()
        self._permissions = permissions
        self._secrets = tuple(secrets)

    def prepare_preview(self, call: ToolCallOutput) -> ToolPreview:
        """Validate tool args and compute a diff or command preview before human approval."""
        category = TOOL_CATEGORIES.get(call.tool)
        if category is None:
            raise ToolSecurityError(f"Unknown tool '{call.tool}'.")

        args = call.args
        if call.tool == "write_file":
            rel, diff = preview_write_file(
                self._root,
                _get_str(args, "path"),
                _get_str(args, "content"),
            )
            return ToolPreview(
                tool=call.tool,
                category=category,
                summary=f"Write file {rel}",
                path=rel,
                diff=diff or None,
            )

        if call.tool == "edit_file":
            rel, diff, count = preview_edit_file(
                self._root,
                _get_str(args, "path"),
                _get_str(args, "target"),
                _get_str(args, "replacement"),
                replace_all=_get_bool(args, "replace_all", default=False),
            )
            return ToolPreview(
                tool=call.tool,
                category=category,
                summary=f"Edit {rel} ({count} replacement{'s' if count != 1 else ''})",
                path=rel,
                diff=diff or None,
            )

        if call.tool == "delete_file":
            rel, diff = preview_delete_file(self._root, _get_str(args, "path"))
            return ToolPreview(
                tool=call.tool,
                category=category,
                summary=f"Delete file {rel}",
                path=rel,
                diff=diff or None,
            )

        if call.tool == "run_command":
            command = _get_str(args, "command")
            cwd = _get_str(args, "cwd", default=".")
            return ToolPreview(
                tool=call.tool,
                category=category,
                summary=f"Run command in {cwd}",
                command=command,
                cwd=cwd,
            )

        path = _get_optional_str(args, "path")
        return ToolPreview(
            tool=call.tool,
            category=category,
            summary=f"Execute {call.tool}",
            path=path,
        )

    async def execute(
        self,
        call: ToolCallOutput,
        *,
        cancel_event: asyncio.Event | None = None,
    ) -> ToolExecResult:
        """Execute a tool call, converting argument/sandbox failures into tool errors."""
        args = call.args
        try:
            if call.tool == "list_dir":
                return list_dir(
                    self._root,
                    _get_str(args, "path", default="."),
                    _get_int(args, "max_depth", default=2),
                )
            if call.tool == "read_file":
                return read_file(
                    self._root,
                    _get_str(args, "path"),
                    _get_int(args, "start_line", default=1),
                    _get_int(args, "end_line", default=300),
                )
            if call.tool == "find_files":
                return find_files(
                    self._root,
                    _get_str(args, "pattern", default="*"),
                    _get_str(args, "path", default="."),
                )
            if call.tool == "grep_search":
                return grep_search(
                    self._root,
                    _get_str(args, "query"),
                    _get_str(args, "path", default="."),
                    use_regex=_get_bool(args, "regex", default=False),
                    glob=_get_str(args, "glob", default="*"),
                )
            if call.tool == "git_status":
                return await run_git_status(self._root)
            if call.tool == "git_diff":
                return await run_git_diff(self._root, _get_optional_str(args, "path"))
            if call.tool == "read_skill":
                skill_name = _get_str(args, "name")
                content = read_library_skill_full(self._root, skill_name)
                return ToolExecResult(
                    ok=True,
                    tool="read_skill",
                    summary=f"Loaded skill '{skill_name}' ({len(content):,} chars)",
                    output=content[:60_000],
                )
            if call.tool == "view_image":
                img = load_image_for_vision(self._root, _get_str(args, "path"))
                return ToolExecResult(
                    ok=True,
                    tool="view_image",
                    summary=(
                        f"Inspected image {img.path} ({img.width}x{img.height}, {img.media_type})"
                    ),
                    output=f"Image attached for visual inspection: {img.path}",
                )
            if call.tool == "write_file":
                return execute_write_file(
                    self._root,
                    _get_str(args, "path"),
                    _get_str(args, "content"),
                )
            if call.tool == "edit_file":
                return execute_edit_file(
                    self._root,
                    _get_str(args, "path"),
                    _get_str(args, "target"),
                    _get_str(args, "replacement"),
                    replace_all=_get_bool(args, "replace_all", default=False),
                )
            if call.tool == "delete_file":
                return execute_delete_file(self._root, _get_str(args, "path"))
            if call.tool == "run_command":
                timeout = _get_int(
                    args,
                    "timeout_seconds",
                    default=self._permissions.command_timeout_seconds,
                )
                return await run_shell_command(
                    self._root,
                    _get_str(args, "command"),
                    cwd=_get_str(args, "cwd", default="."),
                    timeout_seconds=min(timeout, self._permissions.command_timeout_seconds),
                    secrets=self._secrets,
                    cancel_event=cancel_event,
                )
        except (ToolSecurityError, ToolExecutionError, LibraryError, VisionError) as exc:
            return ToolExecResult(
                ok=False,
                tool=call.tool,
                summary=f"Tool error: {exc}",
                output=str(exc),
            )

        return ToolExecResult(
            ok=False,
            tool=call.tool,
            summary=f"Unknown tool '{call.tool}'",
            output=f"Unknown tool '{call.tool}'.",
        )
