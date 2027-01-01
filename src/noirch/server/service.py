"""Single-process async orchestration service backing the FastAPI control plane."""

from __future__ import annotations

import asyncio
import json
import re
import sqlite3
import time
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from noirch.adapters.base import WorkerAdapter
from noirch.adapters.router_api import RouterCatalogError
from noirch.domain.models import (
    Approval,
    ApprovalStatus,
    AuthorKind,
    Channel,
    EventRecord,
    Message,
    Task,
)
from noirch.domain.packets import format_author_label
from noirch.runtime.loop import ApprovalDecision, OrchestrationLoop, RunOutcome
from noirch.runtime.recovery import reconcile_on_startup
from noirch.server.schemas import (
    AgentDetailResponse,
    AgentSummary,
    ApprovalResponse,
    ArtifactContentResponse,
    ArtifactSummary,
    ChannelSummary,
    ChannelUsageResponse,
    EventEnvelopeResponse,
    GitStatusResponse,
    InspectWorkspaceResponse,
    LibraryItemResponse,
    MessageResponse,
    ModelCatalogResponse,
    ModelCheckResponse,
    ModelUsageSummary,
    ProjectFileContentResponse,
    ProjectFileEntryResponse,
    ProjectFilesResponse,
    RecentWorkspaceResponse,
    RolePresetResponse,
    SyncLibraryResponse,
    TaskResponse,
    ToolPermissionsSchema,
    UploadedImageResponse,
    WorkspaceLibraryResponse,
    WorkspaceResponse,
)
from noirch.store.db import initialize_database, open_database
from noirch.store.repository import StateRepository
from noirch.tools import (
    ToolExecutionError,
    list_directory_entries,
    resolve_workspace_path,
    run_git_diff,
    run_git_status,
    to_posix_rel,
    truncate_output,
)
from noirch.workspace.editor import (
    delete_agent as editor_delete_agent,
)
from noirch.workspace.editor import (
    get_agent_detail as editor_get_agent_detail,
)
from noirch.workspace.editor import (
    save_agent as editor_save_agent,
)
from noirch.workspace.editor import (
    update_agent_partial as editor_update_agent_partial,
)
from noirch.workspace.editor import (
    update_workspace_settings as editor_update_workspace_settings,
)
from noirch.workspace.isolation import task_output_dir, validate_artifact_filename
from noirch.workspace.library import (
    library_root_dir,
    list_library_items,
    sync_library_from_antigravity,
)
from noirch.workspace.loader import WorkspaceConfig, load_workspace
from noirch.workspace.manager import (
    WorkspaceLayout,
    WorkspaceTemplate,
    ensure_scratch_workspace,
    init_workspace,
    inspect_workspace_dir,
    is_scratch_workspace,
)
from noirch.workspace.presets import list_role_presets as get_builtin_role_presets
from noirch.workspace.recent import RecentWorkspacesStore
from noirch.workspace.vision import (
    cleanup_channel_attachments,
    extract_image_paths_from_message,
    read_workspace_image_bytes,
    save_uploaded_image,
)

_LEADING_MENTION_RE = re.compile(r"^@[A-Za-z0-9_-]+\s+")
_IMAGE_MARKER_LINE_RE = re.compile(r"(?m)^\[Image:\s*[^\]\r\n]+\]\s*$")


def clean_display_path(path: Path | str) -> str:
    raw = str(path)
    if raw.startswith("\\\\?\\UNC\\"):
        return "\\\\" + raw[8:]
    if raw.startswith("\\\\?\\"):
        return raw[4:]
    return raw


def detect_git_info(root_dir: Path) -> tuple[bool, str | None]:
    git_entry = root_dir / ".git"
    if not git_entry.exists():
        return False, None

    head_path: Path | None = None
    if git_entry.is_dir():
        head_path = git_entry / "HEAD"
    elif git_entry.is_file():
        with suppress(OSError):
            first_line = git_entry.read_text(encoding="utf-8", errors="ignore").strip()
            if first_line.lower().startswith("gitdir:"):
                gitdir_raw = first_line.split(":", 1)[1].strip()
                gitdir = Path(gitdir_raw)
                if not gitdir.is_absolute():
                    gitdir = (root_dir / gitdir).resolve()
                head_path = gitdir / "HEAD"

    if head_path is None or not head_path.is_file():
        return True, None

    try:
        head_text = head_path.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return True, None

    if head_text.startswith("ref:"):
        ref = head_text.split(":", 1)[1].strip()
        prefix = "refs/heads/"
        return True, ref[len(prefix) :] if ref.startswith(prefix) else ref

    if len(head_text) >= 7 and all(ch in "0123456789abcdefABCDEF" for ch in head_text[:7]):
        return True, head_text[:7]

    return True, None


def derive_channel_title(messages: list[Message]) -> str | None:
    if not messages:
        return None
    primary = next((m for m in messages if m.author_kind is AuthorKind.HUMAN), messages[0])
    without_images = _IMAGE_MARKER_LINE_RE.sub("", primary.content)
    collapsed = " ".join(without_images.split())
    if not collapsed:
        return "Image attachment" if extract_image_paths_from_message(primary.content) else None
    stripped = _LEADING_MENTION_RE.sub("", collapsed).strip()
    candidate = stripped if stripped else collapsed
    if len(candidate) > 64:
        return candidate[:63].rstrip() + "…"
    return candidate


def _parse_json_object(raw: str) -> dict[str, object]:
    try:
        parsed: object = json.loads(raw)
    except ValueError:
        return {}
    if isinstance(parsed, dict):
        return cast(dict[str, object], parsed)
    return {}


def _task_to_response(task: Task) -> TaskResponse:
    return TaskResponse(
        id=task.id,
        channel_id=task.channel_id,
        parent_task_id=task.parent_task_id,
        owner_agent_id=task.owner_agent_id,
        status=task.status.value,
        turn_count=task.turn_count,
        hop_count=task.hop_count,
        attempts=task.attempts,
        last_error=task.last_error,
        created_at=task.created_at,
        updated_at=task.updated_at,
        model_override=task.model_override,
    )


def _approval_to_response(approval: Approval) -> ApprovalResponse:
    return ApprovalResponse(
        id=approval.id,
        task_id=approval.task_id,
        agent_id=approval.agent_id,
        action_kind=approval.action_kind.value,
        summary=approval.summary,
        payload=_parse_json_object(approval.payload_json),
        status=approval.status.value,
        feedback=approval.feedback,
        created_at=approval.created_at,
        resolved_at=approval.resolved_at,
    )


def _event_to_envelope(event: EventRecord) -> dict[str, object]:
    return {
        "seq": event.seq,
        "event_id": event.event_id,
        "type": event.type,
        "channel_id": event.channel_id,
        "task_id": event.task_id,
        "timestamp": event.created_at,
        "payload": _parse_json_object(event.payload_json),
    }


class OrchestratorService:
    """Owns SQLite connection, background channel runners, approvals, and WS wakeups."""

    def __init__(
        self,
        *,
        workspace: WorkspaceConfig,
        adapter: WorkerAdapter,
        recent_store: RecentWorkspacesStore | None = None,
    ) -> None:
        self._workspace = workspace
        self._adapter = adapter
        self._recent_store = recent_store if recent_store is not None else RecentWorkspacesStore()
        self._workspace_generation = 0
        self._conn: sqlite3.Connection | None = None
        self._repo: StateRepository | None = None
        self._runners: dict[str, asyncio.Task[RunOutcome]] = {}
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._approval_futures: dict[str, asyncio.Future[ApprovalDecision]] = {}
        self._approval_channels: dict[str, str] = {}
        self._presubmitted_decisions: dict[str, ApprovalDecision] = {}
        self._subscribers: set[asyncio.Event] = set()
        self._agent_names = {agent.id: agent.name for agent in workspace.agents}
        self._live_streams: dict[str, dict[str, str]] = {}
        self._stream_version = 0
        self._last_stream_notify: dict[str, float] = {}

    @property
    def workspace(self) -> WorkspaceConfig:
        return self._workspace

    @property
    def workspace_generation(self) -> int:
        return self._workspace_generation

    @property
    def stream_version(self) -> int:
        return self._stream_version

    def get_live_streams(self, channel_id: str | None = None) -> list[dict[str, str]]:
        if channel_id is not None:
            entry = self._live_streams.get(channel_id)
            return [dict(entry)] if entry is not None else []
        return [dict(entry) for entry in self._live_streams.values()]

    def _on_stream_chunk(
        self,
        channel_id: str,
        task_id: str,
        agent_id: str,
        model: str,
        delta: str,
    ) -> None:
        if not delta:
            return
        entry = self._live_streams.get(channel_id)
        is_first = (
            entry is None or entry.get("task_id") != task_id or entry.get("agent_id") != agent_id
        )
        if entry is None or entry.get("task_id") != task_id or entry.get("agent_id") != agent_id:
            self._live_streams[channel_id] = {
                "channel_id": channel_id,
                "task_id": task_id,
                "agent_id": agent_id,
                "model": model,
                "text": delta,
            }
        else:
            entry["text"] = entry["text"] + delta
            entry["model"] = model
        self._stream_version += 1
        now = time.monotonic()
        last = self._last_stream_notify.get(channel_id, 0.0)
        if is_first or now - last >= 0.04:
            self._last_stream_notify[channel_id] = now
            self.notify_events()

    def _clear_live_stream(self, channel_id: str) -> None:
        removed_stream = self._live_streams.pop(channel_id, None)
        _ = self._last_stream_notify.pop(channel_id, None)
        if removed_stream is not None:
            self._stream_version += 1
            self.notify_events()

    def _clear_all_live_streams(self) -> None:
        if self._live_streams:
            self._live_streams.clear()
            self._last_stream_notify.clear()
            self._stream_version += 1

    def _require_repo(self) -> StateRepository:
        if self._repo is None:
            raise RuntimeError("OrchestratorService is not started.")
        return self._repo

    def start(self) -> None:
        """Open SQLite WAL database, run migrations, and reconcile interrupted state."""
        if self._conn is not None:
            return
        conn = open_database(self._workspace.db_path())
        initialize_database(conn)
        repo = StateRepository(conn)
        reconcile_on_startup(repo)
        self._conn = conn
        self._repo = repo
        if not is_scratch_workspace(self._workspace.root_dir):
            with suppress(OSError):
                _ = self._recent_store.record(self._workspace)

    async def _stop_runtime(self) -> None:
        for event in self._cancel_events.values():
            event.set()
        for future in list(self._approval_futures.values()):
            if not future.done():
                future.set_result(ApprovalDecision(choice="cancel"))
        tasks = list(self._runners.values())
        for task in tasks:
            task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task
        self._runners.clear()
        self._cancel_events.clear()
        self._approval_futures.clear()
        self._approval_channels.clear()
        self._presubmitted_decisions.clear()
        self._clear_all_live_streams()

        if self._conn is not None:
            self._conn.close()
            self._conn = None
            self._repo = None

    async def close(self) -> None:
        """Cancel active runners cleanly and close the SQLite connection."""
        await self._stop_runtime()
        self.notify_events()

    async def switch_workspace(self, workspace_dir: Path | str) -> WorkspaceResponse:
        """Validate target workspace first, then cleanly switch DB and notify WS listeners."""
        new_ws = load_workspace(workspace_dir)
        await self._stop_runtime()
        self._workspace = new_ws
        self._agent_names = {agent.id: agent.name for agent in new_ws.agents}
        self._workspace_generation += 1
        self.start()
        self.notify_events()
        return self.get_workspace_response()

    async def init_and_switch_workspace(
        self,
        *,
        path: str,
        name: str | None,
        template: WorkspaceTemplate,
        layout: WorkspaceLayout,
        create_dir: bool,
    ) -> WorkspaceResponse:
        """Scaffold a new workspace on disk and switch the live service to it."""
        created = init_workspace(
            path,
            name=name,
            template=template,
            layout=layout,
            create_dir=create_dir,
        )
        return await self.switch_workspace(created.root_dir)

    async def switch_to_scratch_workspace(self) -> WorkspaceResponse:
        """Ensure the built-in No Project scratchpad exists and switch to it."""
        scratch_ws = ensure_scratch_workspace()
        return await self.switch_workspace(scratch_ws.root_dir)

    def list_recent_workspaces(self) -> list[RecentWorkspaceResponse]:
        return [
            RecentWorkspaceResponse(
                name=entry.name,
                path=clean_display_path(entry.path),
                last_opened_at=entry.last_opened_at,
                exists=entry.exists,
            )
            for entry in self._recent_store.list_recent()
            if not is_scratch_workspace(entry.path)
        ]

    def inspect_workspace(self, path: str) -> InspectWorkspaceResponse:
        info = inspect_workspace_dir(path)
        return InspectWorkspaceResponse(
            path=clean_display_path(info.path),
            exists=info.exists,
            is_dir=info.is_dir,
            has_workspace=info.has_workspace,
            workspace_name=info.workspace_name,
            error=info.error,
        )

    def notify_events(self) -> None:
        for event in list(self._subscribers):
            event.set()

    def subscribe_events(self) -> asyncio.Event:
        event = asyncio.Event()
        self._subscribers.add(event)
        return event

    def unsubscribe_events(self, event: asyncio.Event) -> None:
        self._subscribers.discard(event)

    def _build_loop(self) -> OrchestrationLoop:
        repo = self._require_repo()
        return OrchestrationLoop(
            workspace=self._workspace,
            repo=repo,
            adapter=self._adapter,
            approval_handler=self._await_approval,
            on_state_change=self.notify_events,
            on_stream_chunk=self._on_stream_chunk,
            on_stream_end=self._clear_live_stream,
        )

    async def _await_approval(self, approval: Approval, task: Task) -> ApprovalDecision:
        queued = self._presubmitted_decisions.pop(approval.id, None)
        if queued is not None:
            return queued

        loop = asyncio.get_running_loop()
        future: asyncio.Future[ApprovalDecision] = loop.create_future()
        self._approval_futures[approval.id] = future
        self._approval_channels[approval.id] = task.channel_id
        self.notify_events()
        try:
            return await future
        finally:
            _ = self._approval_futures.pop(approval.id, None)
            _ = self._approval_channels.pop(approval.id, None)

    def _spawn_runner(
        self,
        channel_id: str,
        root_task_id: str,
        *,
        resume_task_id: str | None = None,
    ) -> None:
        existing = self._runners.get(channel_id)
        if existing is not None and not existing.done():
            return
        cancel_event = asyncio.Event()
        self._cancel_events[channel_id] = cancel_event
        orch = self._build_loop()

        async def _run() -> RunOutcome:
            try:
                if resume_task_id is not None:
                    return await orch.resume_task(resume_task_id, cancel_event=cancel_event)
                return await orch.run_channel(
                    channel_id,
                    root_task_id,
                    cancel_event=cancel_event,
                )
            finally:
                _ = self._runners.pop(channel_id, None)
                _ = self._cancel_events.pop(channel_id, None)
                self._clear_live_stream(channel_id)
                self.notify_events()

        self._runners[channel_id] = asyncio.create_task(_run())

    def get_workspace_response(self) -> WorkspaceResponse:
        ws = self._workspace
        is_git_repo, git_branch = detect_git_info(ws.root_dir)
        return WorkspaceResponse(
            name=ws.name,
            root_dir=clean_display_path(ws.root_dir),
            lead_agent_id=ws.lead_agent_id,
            approval_on=sorted(ws.approval_on),
            max_turns_per_task=ws.limits.max_turns_per_task,
            max_hops_per_request=ws.limits.max_hops_per_request,
            packet_char_budget=ws.limits.packet_char_budget,
            turn_timeout_seconds=ws.limits.turn_timeout_seconds,
            agents=[
                AgentSummary(
                    id=a.id,
                    name=a.name,
                    role=a.role,
                    model=a.model,
                    temperature=a.temperature,
                )
                for a in ws.agents
            ],
            tools=ToolPermissionsSchema(
                enabled=ws.tools.enabled,
                read_only=ws.tools.read_only.value,
                file_write=ws.tools.file_write.value,
                shell_exec=ws.tools.shell_exec.value,
                max_tool_steps_per_turn=ws.tools.max_tool_steps_per_turn,
                command_timeout_seconds=ws.tools.command_timeout_seconds,
            ),
            is_git_repo=is_git_repo,
            git_branch=git_branch,
            is_scratch=is_scratch_workspace(ws.root_dir),
            outputs_dir=clean_display_path(ws.outputs_root()),
            active_rules=list(ws.active_rules),
            active_skills=list(ws.active_skills),
        )

    async def check_models(self) -> ModelCheckResponse:
        try:
            available = await self._adapter.list_models()
        except RouterCatalogError as exc:
            return ModelCheckResponse(ok=False, missing_models=[], error=str(exc))
        if available is None:
            return ModelCheckResponse(ok=True, missing_models=[], error=None)
        required = {agent.model for agent in self._workspace.agents}
        missing = sorted(required - available)
        return ModelCheckResponse(ok=len(missing) == 0, missing_models=missing, error=None)

    async def list_available_models(self) -> ModelCatalogResponse:
        try:
            available = await self._adapter.list_models()
        except RouterCatalogError as exc:
            return ModelCatalogResponse(models=[], error=str(exc))
        if available is None:
            return ModelCatalogResponse(models=[], error=None)
        return ModelCatalogResponse(models=sorted(available), error=None)

    def _apply_reloaded_workspace(self, updated: WorkspaceConfig) -> WorkspaceResponse:
        self._workspace = updated
        self._agent_names = {agent.id: agent.name for agent in updated.agents}
        if not is_scratch_workspace(updated.root_dir):
            with suppress(OSError):
                _ = self._recent_store.record(updated)
        self.notify_events()
        return self.get_workspace_response()

    def list_role_presets(self) -> list[RolePresetResponse]:
        return [
            RolePresetResponse(
                id=preset.id,
                name=preset.name,
                category=preset.category,
                role=preset.role,
                summary=preset.summary,
                system_prompt=preset.system_prompt,
            )
            for preset in get_builtin_role_presets()
        ]

    def get_workspace_library(self) -> WorkspaceLibraryResponse:
        rules, skills = list_library_items(self._workspace.root_dir)
        return WorkspaceLibraryResponse(
            library_root=clean_display_path(library_root_dir()),
            active_rules=list(self._workspace.active_rules),
            active_skills=list(self._workspace.active_skills),
            rules=[
                LibraryItemResponse(
                    id=item.id,
                    name=item.name,
                    kind=item.kind,
                    category=item.category,
                    description=item.description,
                    char_count=item.char_count,
                    est_tokens=item.est_tokens,
                    source=item.source,
                )
                for item in rules
            ],
            skills=[
                LibraryItemResponse(
                    id=item.id,
                    name=item.name,
                    kind=item.kind,
                    category=item.category,
                    description=item.description,
                    char_count=item.char_count,
                    est_tokens=item.est_tokens,
                    source=item.source,
                )
                for item in skills
            ],
        )

    def sync_library(self) -> SyncLibraryResponse:
        rules_synced, skills_synced = sync_library_from_antigravity()
        return SyncLibraryResponse(
            rules_synced=rules_synced,
            skills_synced=skills_synced,
            library_root=clean_display_path(library_root_dir()),
        )

    def get_channel_usage(self, channel_id: str) -> ChannelUsageResponse:
        repo = self._require_repo()
        if repo.get_channel(channel_id) is None:
            raise KeyError(f"Channel '{channel_id}' not found.")

        per_model: dict[str, list[int | bool]] = {}
        total_turns = 0
        prompt_total = 0
        completion_total = 0
        grand_total = 0
        has_estimated = False
        last_context_chars = 0

        for ev in repo.list_events(channel_id, after_seq=0):
            if ev.type != "token_usage":
                continue
            payload = _parse_json_object(ev.payload_json)
            model = str(payload.get("model", "unknown"))
            raw_p = payload.get("prompt_tokens")
            raw_c = payload.get("completion_tokens")
            raw_t = payload.get("total_tokens")
            raw_est = payload.get("estimated")
            raw_ctx = payload.get("context_chars")

            p_tok = raw_p if isinstance(raw_p, int) and not isinstance(raw_p, bool) else 0
            c_tok = raw_c if isinstance(raw_c, int) and not isinstance(raw_c, bool) else 0
            t_tok = (
                raw_t if isinstance(raw_t, int) and not isinstance(raw_t, bool) else (p_tok + c_tok)
            )
            est = bool(raw_est)
            ctx = raw_ctx if isinstance(raw_ctx, int) and not isinstance(raw_ctx, bool) else 0

            bucket = per_model.setdefault(model, [0, 0, 0, 0, False])
            bucket[0] = int(bucket[0]) + 1
            bucket[1] = int(bucket[1]) + p_tok
            bucket[2] = int(bucket[2]) + c_tok
            bucket[3] = int(bucket[3]) + t_tok
            bucket[4] = bool(bucket[4]) or est

            total_turns += 1
            prompt_total += p_tok
            completion_total += c_tok
            grand_total += t_tok
            has_estimated = has_estimated or est
            if ctx > 0:
                last_context_chars = ctx

        models = [
            ModelUsageSummary(
                model=model_id,
                turns=int(stats[0]),
                prompt_tokens=int(stats[1]),
                completion_tokens=int(stats[2]),
                total_tokens=int(stats[3]),
                estimated=bool(stats[4]),
            )
            for model_id, stats in sorted(
                per_model.items(),
                key=lambda item: int(item[1][3]),
                reverse=True,
            )
        ]

        return ChannelUsageResponse(
            channel_id=channel_id,
            total_turns=total_turns,
            prompt_tokens=prompt_total,
            completion_tokens=completion_total,
            total_tokens=grand_total,
            has_estimated=has_estimated,
            last_context_chars=last_context_chars,
            packet_char_budget=self._workspace.limits.packet_char_budget,
            models=models,
        )

    def get_agent_detail(self, agent_id: str) -> AgentDetailResponse:
        detail = editor_get_agent_detail(self._workspace.root_dir, agent_id)
        return AgentDetailResponse(
            id=detail.id,
            name=detail.name,
            role=detail.role,
            model=detail.model,
            prompt_file=detail.prompt_file,
            system_prompt=detail.system_prompt,
            temperature=detail.temperature,
        )

    def create_agent(
        self,
        *,
        agent_id: str,
        name: str,
        role: str,
        model: str,
        system_prompt: str,
        temperature: float | None = None,
    ) -> WorkspaceResponse:
        updated = editor_save_agent(
            self._workspace.root_dir,
            agent_id=agent_id,
            name=name,
            role=role,
            model=model,
            system_prompt=system_prompt,
            temperature=temperature,
            is_new=True,
        )
        return self._apply_reloaded_workspace(updated)

    def update_agent(
        self,
        agent_id: str,
        *,
        name: str | None = None,
        role: str | None = None,
        model: str | None = None,
        system_prompt: str | None = None,
        temperature: float | None = None,
        update_temperature: bool = False,
    ) -> WorkspaceResponse:
        updated = editor_update_agent_partial(
            self._workspace.root_dir,
            agent_id,
            name=name,
            role=role,
            model=model,
            system_prompt=system_prompt,
            temperature=temperature,
            update_temperature=update_temperature,
        )
        return self._apply_reloaded_workspace(updated)

    def delete_agent(self, agent_id: str) -> WorkspaceResponse:
        updated = editor_delete_agent(self._workspace.root_dir, agent_id)
        return self._apply_reloaded_workspace(updated)

    def update_workspace_settings(
        self,
        *,
        name: str | None = None,
        lead_agent_id: str | None = None,
        approval_on: list[str] | None = None,
        max_turns_per_task: int | None = None,
        max_hops_per_request: int | None = None,
        packet_char_budget: int | None = None,
        turn_timeout_seconds: int | None = None,
        tools_enabled: bool | None = None,
        tools_read_only: str | None = None,
        tools_file_write: str | None = None,
        tools_shell_exec: str | None = None,
        max_tool_steps_per_turn: int | None = None,
        command_timeout_seconds: int | None = None,
        active_rules: list[str] | None = None,
        active_skills: list[str] | None = None,
    ) -> WorkspaceResponse:
        updated = editor_update_workspace_settings(
            self._workspace.root_dir,
            name=name,
            lead_agent=lead_agent_id,
            approval_on=approval_on,
            max_turns_per_task=max_turns_per_task,
            max_hops_per_request=max_hops_per_request,
            packet_char_budget=packet_char_budget,
            turn_timeout_seconds=turn_timeout_seconds,
            tools_enabled=tools_enabled,
            tools_read_only=tools_read_only,
            tools_file_write=tools_file_write,
            tools_shell_exec=tools_shell_exec,
            max_tool_steps_per_turn=max_tool_steps_per_turn,
            command_timeout_seconds=command_timeout_seconds,
            active_rules=active_rules,
            active_skills=active_skills,
        )
        return self._apply_reloaded_workspace(updated)

    def list_project_files(self, rel_path: str = ".") -> ProjectFilesResponse:
        clean_path, entries = list_directory_entries(self._workspace.root_dir, rel_path)
        return ProjectFilesResponse(
            path=clean_path,
            entries=[
                ProjectFileEntryResponse(
                    name=item.name,
                    path=item.path,
                    kind=item.kind,
                    size_bytes=item.size_bytes,
                )
                for item in entries
            ],
        )

    def read_project_file(self, rel_path: str) -> ProjectFileContentResponse:
        resolved = resolve_workspace_path(
            self._workspace.root_dir,
            rel_path,
            allow_root=False,
            forbid_state_db=False,
        )
        if not resolved.exists():
            raise KeyError(f"File not found: {rel_path}")
        if not resolved.is_file():
            raise ToolExecutionError(f"Path is not a regular file: {rel_path}")
        raw = resolved.read_bytes()
        if b"\x00" in raw[:8192]:
            raise ToolExecutionError(f"Refusing to preview binary file: {rel_path}")
        text = raw.decode("utf-8", errors="replace")
        bounded, truncated = truncate_output(text, max_chars=200_000)
        return ProjectFileContentResponse(
            path=to_posix_rel(self._workspace.root_dir, resolved),
            content=bounded,
            truncated=truncated,
        )

    async def get_git_status(self) -> GitStatusResponse:
        status_res = await run_git_status(self._workspace.root_dir)
        if not status_res.ok:
            return GitStatusResponse(ok=False, status=status_res.output, diff=None)
        diff_res = await run_git_diff(self._workspace.root_dir)
        return GitStatusResponse(
            ok=True,
            status=status_res.output,
            diff=diff_res.diff if diff_res.ok else None,
        )

    def list_channel_events(self, channel_id: str) -> list[EventEnvelopeResponse]:
        repo = self._require_repo()
        if repo.get_channel(channel_id) is None:
            raise KeyError(f"Channel '{channel_id}' not found.")
        return [
            EventEnvelopeResponse(
                seq=ev.seq,
                event_id=ev.event_id,
                type=ev.type,
                channel_id=ev.channel_id,
                task_id=ev.task_id,
                timestamp=ev.created_at,
                payload=_parse_json_object(ev.payload_json),
            )
            for ev in repo.list_events(channel_id, after_seq=0)
        ]

    def upload_image(
        self,
        *,
        filename: str,
        media_type: str,
        data_base64: str,
    ) -> UploadedImageResponse:
        saved = save_uploaded_image(
            self._workspace.root_dir,
            filename=filename,
            media_type=media_type,
            data_base64=data_base64,
        )
        return UploadedImageResponse(
            id=saved.id,
            path=saved.path,
            filename=saved.filename,
            media_type=saved.media_type,
            width=saved.width,
            height=saved.height,
            size_bytes=saved.size_bytes,
        )

    def read_attachment_image(self, rel_path: str) -> tuple[bytes, str]:
        return read_workspace_image_bytes(self._workspace.root_dir, rel_path)

    def start_new_task(
        self,
        request_text: str,
        *,
        model_override: str | None = None,
        channel_id: str | None = None,
        active_rules: list[str] | None = None,
        active_skills: list[str] | None = None,
        attachments: list[str] | None = None,
    ) -> tuple[Channel, Task]:
        orch = self._build_loop()
        cleaned_channel_id = channel_id.strip() if channel_id and channel_id.strip() else None
        if cleaned_channel_id is not None:
            existing = self._runners.get(cleaned_channel_id)
            if existing is not None and not existing.done():
                raise ValueError("Channel already has an active run.")
            channel, root_task = orch.create_followup_request(
                cleaned_channel_id,
                request_text,
                model_override=model_override,
                active_rules=active_rules,
                active_skills=active_skills,
                attachments=attachments,
            )
            self._spawn_runner(channel.id, root_task.id)
            return channel, root_task
        channel, root_task = orch.create_request(
            request_text,
            model_override=model_override,
            active_rules=active_rules,
            active_skills=active_skills,
            attachments=attachments,
        )
        self._spawn_runner(channel.id, root_task.id)
        return channel, root_task

    async def delete_channel(self, channel_id: str) -> None:
        repo = self._require_repo()
        if repo.get_channel(channel_id) is None:
            raise KeyError(f"Channel '{channel_id}' not found.")

        cancel_event = self._cancel_events.get(channel_id)
        if cancel_event is not None:
            cancel_event.set()
        for apr_id, ch_id in list(self._approval_channels.items()):
            if ch_id == channel_id:
                fut = self._approval_futures.get(apr_id)
                if fut is not None and not fut.done():
                    fut.set_result(ApprovalDecision(choice="cancel"))
                _ = self._presubmitted_decisions.pop(apr_id, None)

        runner = self._runners.get(channel_id)
        if runner is not None:
            runner.cancel()
            with suppress(asyncio.CancelledError):
                await runner
            _ = self._runners.pop(channel_id, None)
        _ = self._cancel_events.pop(channel_id, None)

        image_paths: list[str] = []
        for msg in repo.list_messages(channel_id):
            image_paths.extend(extract_image_paths_from_message(msg.content))

        deleted = repo.delete_channel(channel_id)
        if not deleted:
            raise KeyError(f"Channel '{channel_id}' not found.")
        cleanup_channel_attachments(self._workspace.root_dir, image_paths)
        self._clear_live_stream(channel_id)
        self.notify_events()

    def resume_task(self, task_id: str) -> tuple[str, str]:
        repo = self._require_repo()
        task = repo.get_task(task_id)
        if task is None:
            raise KeyError(f"Task '{task_id}' not found.")
        root_task_id = repo.find_root_task_id(task_id)
        self._spawn_runner(task.channel_id, root_task_id, resume_task_id=task_id)
        return task.channel_id, root_task_id

    def cancel_task(self, task_id: str) -> list[str]:
        repo = self._require_repo()
        task = repo.get_task(task_id)
        if task is None:
            raise KeyError(f"Task '{task_id}' not found.")
        root_task_id = repo.find_root_task_id(task_id)

        cancel_event = self._cancel_events.get(task.channel_id)
        if cancel_event is not None:
            cancel_event.set()
        for apr_id, ch_id in list(self._approval_channels.items()):
            if ch_id == task.channel_id:
                fut = self._approval_futures.get(apr_id)
                if fut is not None and not fut.done():
                    fut.set_result(ApprovalDecision(choice="cancel"))

        cancelled = repo.cancel_task_tree(root_task_id, now=datetime.now(UTC).isoformat())
        self._clear_live_stream(task.channel_id)
        self.notify_events()
        return cancelled

    def respond_approval(self, approval_id: str, decision: ApprovalDecision) -> None:
        repo = self._require_repo()
        approval = repo.get_approval(approval_id)
        if approval is None:
            raise KeyError(f"Approval '{approval_id}' not found.")
        if approval.status is not ApprovalStatus.PENDING:
            raise ValueError(
                f"Approval '{approval_id}' is already resolved ({approval.status.value})."
            )

        future = self._approval_futures.get(approval_id)
        if future is not None and not future.done():
            future.set_result(decision)
            return

        # No live runner is waiting (e.g. after server restart): queue and resume.
        self._presubmitted_decisions[approval_id] = decision
        _ = self.resume_task(approval.task_id)

    def list_channels(self) -> list[ChannelSummary]:
        repo = self._require_repo()
        summaries: list[ChannelSummary] = []
        for ch in repo.list_channels():
            tasks = repo.list_tasks(ch.id)
            pending = repo.list_pending_approvals(ch.id)
            root_task = next((t for t in reversed(tasks) if t.parent_task_id is None), None)
            title = derive_channel_title(repo.list_messages(ch.id))
            summaries.append(
                ChannelSummary(
                    id=ch.id,
                    workspace_name=ch.workspace_name,
                    lead_agent_id=ch.lead_agent_id,
                    status=ch.status.value,
                    created_at=ch.created_at,
                    task_count=len(tasks),
                    pending_approvals=len(pending),
                    root_status=root_task.status.value if root_task is not None else None,
                    title=title,
                )
            )
        return summaries

    def list_tasks(self, channel_id: str | None = None) -> list[TaskResponse]:
        repo = self._require_repo()
        if channel_id is not None:
            if repo.get_channel(channel_id) is None:
                raise KeyError(f"Channel '{channel_id}' not found.")
            return [_task_to_response(t) for t in repo.list_tasks(channel_id)]
        results: list[TaskResponse] = []
        for ch in repo.list_channels():
            results.extend(_task_to_response(t) for t in repo.list_tasks(ch.id))
        return results

    def get_transcript(self, channel_id: str) -> list[MessageResponse]:
        repo = self._require_repo()
        if repo.get_channel(channel_id) is None:
            raise KeyError(f"Channel '{channel_id}' not found.")
        return [
            MessageResponse(
                id=msg.id,
                channel_id=msg.channel_id,
                task_id=msg.task_id,
                author_kind=msg.author_kind.value,
                author_id=msg.author_id,
                author_label=format_author_label(msg, self._agent_names),
                content=msg.content,
                created_at=msg.created_at,
            )
            for msg in repo.list_messages(channel_id)
        ]

    def list_pending_approvals(self, channel_id: str | None = None) -> list[ApprovalResponse]:
        repo = self._require_repo()
        return [_approval_to_response(a) for a in repo.list_pending_approvals(channel_id)]

    def list_event_envelopes(
        self,
        *,
        channel_id: str | None = None,
        after_seq: int = 0,
    ) -> list[dict[str, object]]:
        repo = self._require_repo()
        return [_event_to_envelope(e) for e in repo.list_events(channel_id, after_seq=after_seq)]

    def list_artifacts(self, task_id: str) -> list[ArtifactSummary]:
        repo = self._require_repo()
        if repo.get_task(task_id) is None:
            raise KeyError(f"Task '{task_id}' not found.")
        out_dir = task_output_dir(self._workspace.root_dir, task_id)
        if not out_dir.is_dir():
            return []
        items: list[ArtifactSummary] = []
        for entry in sorted(out_dir.iterdir(), key=lambda p: p.name):
            if not entry.is_file() or entry.is_symlink():
                continue
            if not entry.resolve().is_relative_to(out_dir):
                continue
            items.append(ArtifactSummary(name=entry.name, size_bytes=entry.stat().st_size))
        return items

    def read_artifact(self, task_id: str, filename: str) -> ArtifactContentResponse:
        safe_name = validate_artifact_filename(filename)
        repo = self._require_repo()
        if repo.get_task(task_id) is None:
            raise KeyError(f"Task '{task_id}' not found.")
        out_dir = task_output_dir(self._workspace.root_dir, task_id)
        target = out_dir / safe_name
        if target.is_symlink():
            raise ValueError("Refusing to read symlink artifact.")
        resolved = target.resolve()
        if not resolved.is_relative_to(out_dir):
            raise ValueError("Artifact path escapes task output directory.")
        if not resolved.is_file():
            raise KeyError(f"Artifact '{safe_name}' not found for task '{task_id}'.")
        return ArtifactContentResponse(
            name=safe_name,
            content=resolved.read_text(encoding="utf-8"),
        )
