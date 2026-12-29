"""Secret-stripped subprocess runner and read-only git inspection helpers."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Sequence
from contextlib import suppress
from pathlib import Path

from noirch.config import redact_secrets
from noirch.tools.filesystem import ToolExecResult
from noirch.tools.sandbox import (
    ToolExecutionError,
    resolve_workspace_path,
    to_posix_rel,
    truncate_output,
)

SENSITIVE_ENV_KEYS: frozenset[str] = frozenset(
    {
        "NOIRCH_ROUTER_API_KEY",
        "NOIRCH_SERVER_TOKEN",
    }
)


def sanitized_subprocess_env() -> dict[str, str]:
    """Copy host env while stripping Noirch secrets before spawning a tool command."""
    return {key: val for key, val in os.environ.items() if key not in SENSITIVE_ENV_KEYS}


async def _terminate_process(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    with suppress(ProcessLookupError, OSError):
        proc.kill()
    with suppress(ProcessLookupError, OSError, TimeoutError):
        await asyncio.wait_for(proc.wait(), timeout=3.0)


async def run_shell_command(
    root: Path,
    command: str,
    *,
    cwd: str = ".",
    timeout_seconds: int = 60,
    secrets: Sequence[str] = (),
    cancel_event: asyncio.Event | None = None,
) -> ToolExecResult:
    """Execute a shell command inside the workspace with timeout, cancel, and redaction."""
    cleaned_cmd = command.strip()
    if not cleaned_cmd:
        raise ToolExecutionError("run_command 'command' must not be empty.")

    cwd_path = resolve_workspace_path(root, cwd, allow_root=True, forbid_state_db=False)
    if not cwd_path.is_dir():
        raise ToolExecutionError(f"Working directory not found: {cwd}")

    effective_timeout = max(5, min(timeout_seconds, 600))
    secret_list = list(secrets)
    for key in SENSITIVE_ENV_KEYS:
        env_val = os.environ.get(key)
        if env_val:
            secret_list.append(env_val)

    try:
        proc = await asyncio.create_subprocess_shell(
            cleaned_cmd,
            cwd=str(cwd_path),
            env=sanitized_subprocess_env(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as exc:
        return ToolExecResult(
            ok=False,
            tool="run_command",
            summary=f"Failed to start command: {exc}",
            output=redact_secrets(str(exc), secret_list),
            exit_code=-1,
        )

    comm_task = asyncio.create_task(proc.communicate())
    cancel_task = asyncio.create_task(cancel_event.wait()) if cancel_event is not None else None
    wait_set: set[asyncio.Task[object]] = {comm_task}
    if cancel_task is not None:
        wait_set.add(cancel_task)

    try:
        done, pending = await asyncio.wait(
            wait_set,
            timeout=effective_timeout,
            return_when=asyncio.FIRST_COMPLETED,
        )
        if cancel_task is not None and cancel_task in done:
            await _terminate_process(proc)
            comm_task.cancel()
            with suppress(asyncio.CancelledError):
                _ = await comm_task
            return ToolExecResult(
                ok=False,
                tool="run_command",
                summary="Command cancelled.",
                output="Command was cancelled before completion.",
                exit_code=-1,
            )
        if not done:
            await _terminate_process(proc)
            comm_task.cancel()
            with suppress(asyncio.CancelledError):
                _ = await comm_task
            if cancel_task is not None:
                cancel_task.cancel()
            return ToolExecResult(
                ok=False,
                tool="run_command",
                summary=f"Command timed out after {effective_timeout}s",
                output=f"Terminated command after exceeding {effective_timeout}s timeout.",
                exit_code=-1,
            )

        for task in pending:
            task.cancel()
            with suppress(asyncio.CancelledError):
                _ = await task

        stdout_bytes, stderr_bytes = await comm_task
    finally:
        if cancel_task is not None and not cancel_task.done():
            cancel_task.cancel()

    stdout_text = stdout_bytes.decode("utf-8", errors="replace").strip()
    stderr_text = stderr_bytes.decode("utf-8", errors="replace").strip()
    parts: list[str] = []
    if stdout_text:
        parts.append(stdout_text)
    if stderr_text:
        parts.append(f"[stderr]\n{stderr_text}")
    combined = "\n\n".join(parts) if parts else "(no output)"
    combined = redact_secrets(combined, secret_list)
    bounded, _ = truncate_output(combined)
    exit_code = proc.returncode if proc.returncode is not None else -1
    rel_cwd = to_posix_rel(root, cwd_path)

    return ToolExecResult(
        ok=(exit_code == 0),
        tool="run_command",
        summary=f"Exit {exit_code} in {rel_cwd}: {cleaned_cmd[:80]}",
        output=bounded,
        exit_code=exit_code,
    )


async def _run_git(root: Path, args: Sequence[str], tool_name: str) -> ToolExecResult:
    try:
        proc = await asyncio.create_subprocess_exec(
            "git",
            *args,
            cwd=str(root.resolve()),
            env=sanitized_subprocess_env(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError:
        return ToolExecResult(
            ok=False,
            tool=tool_name,
            summary="git executable not found",
            output="git is not installed or not available on PATH.",
            exit_code=-1,
        )
    except OSError as exc:
        return ToolExecResult(
            ok=False,
            tool=tool_name,
            summary=f"Failed running git: {exc}",
            output=str(exc),
            exit_code=-1,
        )

    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=15.0)
    except TimeoutError:
        await _terminate_process(proc)
        return ToolExecResult(
            ok=False,
            tool=tool_name,
            summary="git command timed out",
            output="git command exceeded 15s timeout.",
            exit_code=-1,
        )

    stdout_text = stdout_bytes.decode("utf-8", errors="replace").strip()
    stderr_text = stderr_bytes.decode("utf-8", errors="replace").strip()
    exit_code = proc.returncode if proc.returncode is not None else -1
    if exit_code != 0:
        detail = stderr_text or stdout_text or f"git exited with code {exit_code}"
        return ToolExecResult(
            ok=False,
            tool=tool_name,
            summary=f"git returned exit {exit_code}",
            output=detail,
            exit_code=exit_code,
        )
    output, _ = truncate_output(stdout_text if stdout_text else "(clean)")
    return ToolExecResult(
        ok=True,
        tool=tool_name,
        summary="Git output retrieved",
        output=output,
        exit_code=0,
    )


async def run_git_status(root: Path) -> ToolExecResult:
    """Return short git status for `root` without mutating repository state."""
    return await _run_git(root, ("status", "--short", "--branch"), "git_status")


async def run_git_diff(root: Path, path: str | None = None) -> ToolExecResult:
    """Return uncommitted unified git diff for `root` or a single confined path."""
    args: list[str] = ["diff"]
    if path is not None and path.strip():
        resolved = resolve_workspace_path(root, path, allow_root=True, forbid_state_db=False)
        args.extend(["--", to_posix_rel(root, resolved)])
    result = await _run_git(root, args, "git_diff")
    diff_text = result.output if result.ok and result.output != "(clean)" else None
    return ToolExecResult(
        ok=result.ok,
        tool="git_diff",
        summary=result.summary if not result.ok else ("Changes found" if diff_text else "No diff"),
        output=result.output,
        diff=diff_text,
        exit_code=result.exit_code,
    )
