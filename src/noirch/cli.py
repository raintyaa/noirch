"""Command-line entry point for Noirch."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from typing import TextIO, cast

from fastapi import FastAPI

from noirch import __version__
from noirch.adapters.base import WorkerAdapter
from noirch.adapters.router_api import RouterAPIAdapter, RouterCatalogError
from noirch.config import ConfigError, HostConfig, load_host_config
from noirch.domain.models import Approval, ApprovalActionKind, Task, TaskStatus
from noirch.domain.packets import format_author_label
from noirch.runtime.loop import ApprovalDecision, ApprovalHandler, OrchestrationLoop, RunOutcome
from noirch.server.app import create_app
from noirch.server.security import ServerConfig, build_server_config
from noirch.store.db import initialize_database, open_database
from noirch.store.repository import StateRepository
from noirch.workspace.loader import WorkspaceConfig, WorkspaceLoadError, load_workspace
from noirch.workspace.manager import ensure_scratch_workspace

type AdapterFactory = Callable[[HostConfig, WorkspaceConfig], WorkerAdapter]
type InputFn = Callable[[str], str]
type ServeRunner = Callable[[FastAPI, ServerConfig], None]


def _default_serve_runner(app: FastAPI, server_config: ServerConfig) -> None:
    import uvicorn

    uvicorn.run(
        app,
        host=server_config.host,
        port=server_config.port,
        log_level="warning",
    )


def _default_adapter_factory(host_config: HostConfig, workspace: WorkspaceConfig) -> WorkerAdapter:
    return RouterAPIAdapter(
        host_config,
        timeout_seconds=float(workspace.limits.turn_timeout_seconds),
    )


def _format_artifact_preview(payload_json: str) -> str:
    try:
        parsed: object = json.loads(payload_json)
    except ValueError:
        return ""
    if not isinstance(parsed, dict):
        return ""
    body = cast(dict[str, object], parsed)
    raw_artifacts = body.get("artifacts")
    if not isinstance(raw_artifacts, list) or not raw_artifacts:
        return ""
    lines = ["  Proposed artifacts:"]
    for item in cast(list[object], raw_artifacts):
        if isinstance(item, dict):
            item_dict = cast(dict[str, object], item)
            name = item_dict.get("name")
            content = item_dict.get("content")
            if isinstance(name, str) and isinstance(content, str):
                lines.append(f"    - {name} ({len(content):,} chars)")
    return "\n".join(lines)


def _format_tool_preview(payload_json: str) -> str:
    try:
        parsed: object = json.loads(payload_json)
    except ValueError:
        return ""
    if not isinstance(parsed, dict):
        return ""
    body = cast(dict[str, object], parsed)
    tool_name = body.get("tool")
    if not isinstance(tool_name, str):
        return ""
    lines = [f"  Tool: {tool_name}"]
    command = body.get("command")
    cwd = body.get("cwd")
    if isinstance(command, str):
        lines.append(f"  Command: {command}")
    if isinstance(cwd, str):
        lines.append(f"  CWD: {cwd}")
    diff = body.get("diff")
    if isinstance(diff, str) and diff.strip():
        lines.append("  Diff preview:")
        lines.extend(f"    {line}" for line in diff.splitlines()[:40])
    return "\n".join(lines)


def build_terminal_approval_handler(
    input_fn: InputFn,
    out: TextIO,
) -> ApprovalHandler:
    """Create an interactive terminal approval handler for supervised execution."""

    def _handle(approval: Approval, task: Task) -> ApprovalDecision:
        out.write(f"\n[Approval Required] id={approval.id} task={task.id}\n")
        out.write(f"  Action: {approval.action_kind.value} (agent: {approval.agent_id})\n")
        out.write(f"  Summary: {approval.summary}\n")
        preview = (
            _format_tool_preview(approval.payload_json)
            if approval.action_kind is ApprovalActionKind.TOOL_EXEC
            else _format_artifact_preview(approval.payload_json)
        )
        if preview:
            out.write(f"{preview}\n")

        while True:
            try:
                if approval.action_kind is ApprovalActionKind.LIMIT_REACHED:
                    choice = input_fn("Choose [e]xtend (+4 turns) / [f]inalize draft / [c]ancel: ")
                elif approval.action_kind is ApprovalActionKind.ASK_HUMAN:
                    answer = input_fn("Your answer (or 'cancel'): ")
                    cleaned_ans = answer.strip()
                    if cleaned_ans.lower() == "cancel":
                        return ApprovalDecision(choice="cancel")
                    return ApprovalDecision(
                        choice="approve",
                        feedback=cleaned_ans if cleaned_ans else None,
                    )
                else:
                    choice = input_fn("Choose [a]pprove / [r]eject with feedback / [c]ancel: ")
            except (EOFError, KeyboardInterrupt):
                out.write("\nApproval interrupted; cancelling task tree.\n")
                return ApprovalDecision(choice="cancel")

            normalized = choice.strip().lower()
            if approval.action_kind is ApprovalActionKind.LIMIT_REACHED:
                if normalized in {"e", "extend"}:
                    return ApprovalDecision(choice="extend", extra_turns=4)
                if normalized in {"f", "finalize", "finalize_draft"}:
                    return ApprovalDecision(choice="finalize_draft")
                if normalized in {"c", "cancel"}:
                    return ApprovalDecision(choice="cancel")
            else:
                if normalized in {"a", "approve"}:
                    return ApprovalDecision(choice="approve")
                if normalized in {"r", "reject"}:
                    try:
                        feedback = input_fn("Revision feedback (optional): ")
                    except (EOFError, KeyboardInterrupt):
                        return ApprovalDecision(choice="cancel")
                    cleaned = feedback.strip()
                    return ApprovalDecision(choice="reject", feedback=cleaned if cleaned else None)
                if normalized in {"c", "cancel"}:
                    return ApprovalDecision(choice="cancel")

            out.write("Unrecognized choice. Please enter one of the shown options.\n")

    return _handle


async def _validate_models_with_adapter(
    adapter: WorkerAdapter,
    workspace: WorkspaceConfig,
) -> list[str]:
    available = await adapter.list_models()
    if available is None:
        return []
    required = {agent.model for agent in workspace.agents}
    return sorted(required - available)


def _print_outcome(outcome: RunOutcome, out: TextIO) -> int:
    out.write(f"\nChannel: {outcome.channel_id}\n")
    out.write(f"Root task: {outcome.root_task_id}\n")
    out.write(f"Status: {outcome.status.value}\n")
    if outcome.written_artifacts:
        out.write("Written artifacts:\n")
        for path in outcome.written_artifacts:
            out.write(f"  - {path}\n")
    if outcome.last_error:
        out.write(f"Last error: {outcome.last_error}\n")
    if outcome.status is TaskStatus.PAUSED:
        out.write(f"Resume hint: noirch resume <workspace> {outcome.root_task_id}\n")
    if outcome.status is TaskStatus.COMPLETED:
        return 0
    if outcome.status in {TaskStatus.PAUSED, TaskStatus.CANCELLED}:
        return 2
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="noirch",
        description="Lightweight peer-to-peer multi-agent orchestrator.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command")

    check_p = subparsers.add_parser("check", help="Validate workspace config and model IDs.")
    check_p.add_argument("workspace", help="Path to workspace directory.")
    check_p.add_argument(
        "--skip-model-check",
        action="store_true",
        help="Skip validating model IDs against the router /models endpoint.",
    )

    run_p = subparsers.add_parser("run", help="Create a channel and root task and run it.")
    run_p.add_argument("workspace", help="Path to workspace directory.")
    run_p.add_argument("request", help="Initial human request message.")
    run_p.add_argument(
        "--skip-model-check",
        action="store_true",
        help="Skip validating model IDs against the router /models endpoint.",
    )

    resume_p = subparsers.add_parser("resume", help="Resume a paused or waiting task.")
    resume_p.add_argument("workspace", help="Path to workspace directory.")
    resume_p.add_argument("task_id", help="Task ID to resume.")
    resume_p.add_argument(
        "--skip-model-check",
        action="store_true",
        help="Skip validating model IDs against the router /models endpoint.",
    )

    status_p = subparsers.add_parser("status", help="Inspect task tree statuses (read-only).")
    status_p.add_argument("workspace", help="Path to workspace directory.")
    status_p.add_argument("task_id", nargs="?", help="Optional task ID to filter by channel.")

    transcript_p = subparsers.add_parser(
        "transcript",
        help="Display channel message transcript (read-only).",
    )
    transcript_p.add_argument("workspace", help="Path to workspace directory.")
    transcript_p.add_argument("channel_id", help="Channel ID to display.")

    cancel_p = subparsers.add_parser("cancel", help="Cancel a task tree and pending approvals.")
    cancel_p.add_argument("workspace", help="Path to workspace directory.")
    cancel_p.add_argument("task_id", help="Root or branch task ID to cancel.")

    serve_p = subparsers.add_parser(
        "serve",
        help="Run the authenticated loopback-only local control plane.",
    )
    serve_p.add_argument(
        "workspace",
        nargs="?",
        default=None,
        help="Optional workspace path (defaults to No Project scratchpad in NOIRCH_HOME).",
    )
    serve_p.add_argument(
        "--host",
        default="127.0.0.1",
        help="Loopback host to bind (127.0.0.1 or localhost).",
    )
    serve_p.add_argument(
        "--port",
        type=int,
        default=8765,
        help="TCP port to bind (default: 8765).",
    )
    serve_p.add_argument(
        "--skip-model-check",
        action="store_true",
        help="Skip validating model IDs against the router /models endpoint.",
    )

    return parser


def _prepare_runtime(
    workspace_path: str | None,
    *,
    skip_model_check: bool,
    environ: Mapping[str, str] | None,
    adapter_factory: AdapterFactory,
    err: TextIO,
) -> tuple[WorkspaceConfig, WorkerAdapter] | None:
    try:
        workspace = (
            ensure_scratch_workspace() if workspace_path is None else load_workspace(workspace_path)
        )
    except (WorkspaceLoadError, OSError) as exc:
        err.write(f"Workspace error: {exc}\n")
        return None

    try:
        host_config = load_host_config(environ=environ)
    except ConfigError as exc:
        err.write(f"Config error: {exc}\n")
        return None

    adapter = adapter_factory(host_config, workspace)
    if not skip_model_check:
        try:
            missing = asyncio.run(_validate_models_with_adapter(adapter, workspace))
        except RouterCatalogError as exc:
            err.write(f"Model catalog error: {exc}\n")
            return None
        if missing:
            err.write(
                "Missing model IDs in router catalog: "
                + ", ".join(missing)
                + "\nUse --skip-model-check for offline checks.\n"
            )
            return None

    return workspace, adapter


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    adapter_factory: AdapterFactory | None = None,
    approval_handler: ApprovalHandler | None = None,
    serve_runner: ServeRunner | None = None,
    input_fn: InputFn = input,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    out = stdout if stdout is not None else sys.stdout
    err = stderr if stderr is not None else sys.stderr
    factory = adapter_factory if adapter_factory is not None else _default_adapter_factory

    parser = build_parser()
    args = parser.parse_args(argv)
    command = cast(str | None, args.command)
    if command is None:
        parser.print_help(file=out)
        return 0

    if command == "check":
        prepared = _prepare_runtime(
            cast(str | None, args.workspace),
            skip_model_check=bool(args.skip_model_check),
            environ=environ,
            adapter_factory=factory,
            err=err,
        )
        if prepared is None:
            return 1
        workspace, _ = prepared
        model_note = "skipped" if bool(args.skip_model_check) else "validated"
        out.write(
            f"OK: workspace '{workspace.name}' ({len(workspace.agents)} agents, "
            f"lead={workspace.lead_agent_id}, models={model_note}).\n"
        )
        return 0

    if command == "serve":
        try:
            server_config = build_server_config(
                host=str(args.host),
                port=int(args.port),
                environ=environ,
            )
        except ValueError as exc:
            err.write(f"Server config error: {exc}\n")
            return 1

        prepared = _prepare_runtime(
            cast(str | None, args.workspace),
            skip_model_check=bool(args.skip_model_check),
            environ=environ,
            adapter_factory=factory,
            err=err,
        )
        if prepared is None:
            return 1
        workspace, adapter = prepared
        app = create_app(
            workspace=workspace,
            server_config=server_config,
            adapter=adapter,
        )
        out.write(f"NOIRCH_READY url=http://{server_config.host}:{server_config.port}\n")
        if not server_config.token_from_env:
            out.write(f"NOIRCH_TOKEN={server_config.token}\n")
        out.flush()
        runner = serve_runner if serve_runner is not None else _default_serve_runner
        runner(app, server_config)
        return 0

    if command in {"run", "resume"}:
        prepared = _prepare_runtime(
            cast(str | None, args.workspace),
            skip_model_check=bool(args.skip_model_check),
            environ=environ,
            adapter_factory=factory,
            err=err,
        )
        if prepared is None:
            return 1
        workspace, adapter = prepared
        handler = (
            approval_handler
            if approval_handler is not None
            else build_terminal_approval_handler(input_fn, out)
        )

        def _emit_line(line: str) -> None:
            _ = out.write(f"{line}\n")

        conn = open_database(workspace.db_path())
        try:
            initialize_database(conn)
            repo = StateRepository(conn)
            loop = OrchestrationLoop(
                workspace=workspace,
                repo=repo,
                adapter=adapter,
                approval_handler=handler,
                on_progress=_emit_line,
            )
            if command == "run":
                outcome = asyncio.run(loop.start_request(str(args.request)))
            else:
                outcome = asyncio.run(loop.resume_task(str(args.task_id)))
        except ValueError as exc:
            err.write(f"Error: {exc}\n")
            return 1
        finally:
            conn.close()
        return _print_outcome(outcome, out)

    try:
        workspace = load_workspace(str(args.workspace))
    except WorkspaceLoadError as exc:
        err.write(f"Workspace error: {exc}\n")
        return 1

    db_path = workspace.db_path()
    if command in {"status", "transcript"} and not db_path.exists():
        err.write(f"No database found at {db_path}\n")
        return 1

    conn = open_database(db_path)
    try:
        initialize_database(conn)
        repo = StateRepository(conn)

        if command == "status":
            filter_task_id = cast(str | None, args.task_id)
            if filter_task_id is not None:
                task = repo.get_task(filter_task_id)
                if task is None:
                    err.write(f"Task '{filter_task_id}' not found.\n")
                    return 1
                channel_ids = [task.channel_id]
            else:
                channel_ids = [ch.id for ch in repo.list_channels()]

            if not channel_ids:
                out.write("No tasks recorded yet.\n")
                return 0

            for ch_id in channel_ids:
                out.write(f"Channel: {ch_id}\n")
                for t in repo.list_tasks(ch_id):
                    parent_info = f" parent={t.parent_task_id}" if t.parent_task_id else ""
                    err_info = f" error={t.last_error}" if t.last_error else ""
                    out.write(
                        f"  - {t.id} owner={t.owner_agent_id} status={t.status.value} "
                        f"turns={t.turn_count} hops={t.hop_count}{parent_info}{err_info}\n"
                    )
                for apr in repo.list_pending_approvals(ch_id):
                    out.write(
                        f"    [PENDING APPROVAL] {apr.id} task={apr.task_id} "
                        f"kind={apr.action_kind.value}: {apr.summary}\n"
                    )
            return 0

        if command == "transcript":
            ch_id = str(args.channel_id)
            if repo.get_channel(ch_id) is None:
                err.write(f"Channel '{ch_id}' not found.\n")
                return 1
            agent_names = {agent.id: agent.name for agent in workspace.agents}
            for msg in repo.list_messages(ch_id):
                label = format_author_label(msg, agent_names)
                out.write(f"{label} {msg.content}\n")
            return 0

        if command == "cancel":
            target_id = str(args.task_id)
            try:
                cancelled = repo.cancel_task_tree(target_id, now=datetime.now(UTC).isoformat())
            except ValueError as exc:
                err.write(f"Error: {exc}\n")
                return 1
            out.write(f"Cancelled {len(cancelled)} task(s): {', '.join(cancelled) or 'none'}\n")
            return 0
    finally:
        conn.close()

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
