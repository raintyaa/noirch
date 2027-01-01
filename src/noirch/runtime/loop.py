"""Single-process runtime orchestration loop with repair retry and approval gates."""

from __future__ import annotations

import asyncio
import inspect
import json
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, cast

from noirch.adapters.base import (
    AdapterErrorKind,
    StreamingWorkerAdapter,
    TurnError,
    WorkerAdapter,
)
from noirch.domain.guards import LimitCheckResult, check_limits
from noirch.domain.models import (
    AgentAction,
    Approval,
    ApprovalActionKind,
    ApprovalStatus,
    ArtifactProposal,
    AuthorKind,
    Channel,
    ImageAttachment,
    Message,
    Task,
    TaskStatus,
    ToolPermissionMode,
    WorkspaceLimits,
)
from noirch.domain.output import AgentOutput, AgentOutputError, ToolCallOutput, parse_agent_output
from noirch.domain.packets import build_context_packet
from noirch.domain.policy import evaluate_approval_gate, evaluate_tool_permission
from noirch.domain.routing import route_agent_action, route_human_message
from noirch.runtime.recovery import reconcile_on_startup
from noirch.store.repository import StateRepository
from noirch.tools import (
    ToolExecResult,
    ToolExecutionError,
    ToolExecutor,
    ToolSecurityError,
    resolve_workspace_path,
    to_posix_rel,
)
from noirch.workspace.isolation import IsolationError, write_approved_artifacts
from noirch.workspace.library import resolve_active_library_docs
from noirch.workspace.loader import WorkspaceConfig
from noirch.workspace.vision import (
    MAX_IMAGES_PER_TURN,
    VisionError,
    extract_image_paths_from_message,
    load_image_for_vision,
)

type ApprovalChoice = Literal["approve", "reject", "extend", "finalize_draft", "cancel"]


@dataclass(frozen=True)
class ApprovalDecision:
    """Human response to an orchestrator-enforced approval gate."""

    choice: ApprovalChoice
    feedback: str | None = None
    extra_turns: int = 4


type ApprovalHandler = Callable[[Approval, Task], ApprovalDecision | Awaitable[ApprovalDecision]]


@dataclass(frozen=True)
class RunOutcome:
    """Final observable state returned when an orchestration run exits."""

    channel_id: str
    root_task_id: str
    status: TaskStatus
    written_artifacts: tuple[Path, ...]
    last_error: str | None


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


def _extract_artifacts_from_payload(payload_json: str) -> list[ArtifactProposal]:
    try:
        parsed: object = json.loads(payload_json)
    except ValueError:
        return []
    if not isinstance(parsed, dict):
        return []
    raw_items = cast(dict[str, object], parsed).get("artifacts")
    if not isinstance(raw_items, list):
        return []
    proposals: list[ArtifactProposal] = []
    for item in cast(list[object], raw_items):
        if not isinstance(item, dict):
            continue
        item_dict = cast(dict[str, object], item)
        name = item_dict.get("name")
        content = item_dict.get("content")
        if isinstance(name, str) and isinstance(content, str):
            proposals.append(ArtifactProposal(name=name, content=content))
    return proposals


def _extract_handoff_payload(payload_json: str) -> tuple[str | None, str | None]:
    try:
        parsed: object = json.loads(payload_json)
    except ValueError:
        return None, None
    if not isinstance(parsed, dict):
        return None, None
    body = cast(dict[str, object], parsed)
    action = body.get("action")
    target = body.get("target")
    return (
        action if isinstance(action, str) else None,
        target if isinstance(target, str) else None,
    )


def _extract_tool_exec_payload(
    payload_json: str,
) -> tuple[ToolCallOutput | None, list[ToolCallOutput]]:
    try:
        parsed: object = json.loads(payload_json)
    except ValueError:
        return None, []
    if not isinstance(parsed, dict):
        return None, []
    body = cast(dict[str, object], parsed)
    tool_name = body.get("tool")
    raw_args = body.get("args")
    current: ToolCallOutput | None = None
    if isinstance(tool_name, str) and isinstance(raw_args, dict):
        typed_args: dict[str, object] = {}
        for k, v in cast(dict[object, object], raw_args).items():
            if isinstance(k, str):
                typed_args[k] = v
        current = ToolCallOutput(tool=tool_name, args=typed_args)

    remaining: list[ToolCallOutput] = []
    raw_rem = body.get("remaining_calls")
    if isinstance(raw_rem, list):
        for item in cast(list[object], raw_rem):
            if not isinstance(item, dict):
                continue
            item_dict = cast(dict[object, object], item)
            rem_tool = item_dict.get("tool")
            rem_args = item_dict.get("args")
            if isinstance(rem_tool, str):
                typed_rem_args: dict[str, object] = {}
                if isinstance(rem_args, dict):
                    for k, v in cast(dict[object, object], rem_args).items():
                        if isinstance(k, str):
                            typed_rem_args[k] = v
                remaining.append(ToolCallOutput(tool=rem_tool, args=typed_rem_args))
    return current, remaining


def _format_tool_message(result: ToolExecResult) -> str:
    status_label = "OK" if result.ok else "ERROR"
    exit_part = f" (exit {result.exit_code})" if result.exit_code is not None else ""
    body = result.diff if result.diff else result.output
    return f"[Tool: {result.tool} · {status_label}{exit_part}] {result.summary}\n{body}"


def _effective_action(decision_kind: str) -> AgentAction:
    if decision_kind == "propose_final":
        return AgentAction.FINAL
    if decision_kind == "assign_subtask":
        return AgentAction.ASSIGN
    if decision_kind == "transfer_owner":
        return AgentAction.TRANSFER
    if decision_kind == "ask_human":
        return AgentAction.ASK_HUMAN
    return AgentAction.REPLY


class OrchestrationLoop:
    """Drives claim -> packet -> adapter -> validate -> gate -> commit cycles."""

    def __init__(
        self,
        *,
        workspace: WorkspaceConfig,
        repo: StateRepository,
        adapter: WorkerAdapter,
        approval_handler: ApprovalHandler,
        now_fn: Callable[[], str] = _utc_now,
        id_fn: Callable[[], str] = _new_id,
        on_progress: Callable[[str], None] | None = None,
        on_state_change: Callable[[], None] | None = None,
        on_stream_chunk: Callable[[str, str, str, str, str], None] | None = None,
        on_stream_end: Callable[[str], None] | None = None,
        tool_secrets: Sequence[str] = (),
    ) -> None:
        self._workspace = workspace
        self._repo = repo
        self._adapter = adapter
        self._approval_handler = approval_handler
        self._now_fn = now_fn
        self._id_fn = id_fn
        self._on_progress = on_progress
        self._on_state_change = on_state_change
        self._on_stream_chunk = on_stream_chunk
        self._on_stream_end = on_stream_end
        self._tool_secrets = tuple(tool_secrets)
        self._tool_executor = ToolExecutor(
            workspace.root_dir,
            workspace.tools,
            secrets=self._tool_secrets,
        )

    def _emit(self, text: str) -> None:
        if self._on_progress is not None:
            self._on_progress(text)

    def _notify(self) -> None:
        if self._on_state_change is not None:
            self._on_state_change()

    def _resolve_channel_library_selection(
        self,
        channel_id: str,
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        events = self._repo.list_events(channel_id)
        for ev in reversed(events):
            if ev.type != "channel_library_config":
                continue
            try:
                parsed: object = json.loads(ev.payload_json)
            except ValueError:
                continue
            if not isinstance(parsed, dict):
                continue
            body = cast(dict[str, object], parsed)
            raw_rules = body.get("active_rules")
            raw_skills = body.get("active_skills")
            rules = (
                tuple(str(r) for r in cast(list[object], raw_rules) if isinstance(r, str))
                if isinstance(raw_rules, list)
                else self._workspace.active_rules
            )
            skills = (
                tuple(str(s) for s in cast(list[object], raw_skills) if isinstance(s, str))
                if isinstance(raw_skills, list)
                else self._workspace.active_skills
            )
            return rules, skills
        return self._workspace.active_rules, self._workspace.active_skills

    def _record_library_selection(
        self,
        channel_id: str,
        task_id: str,
        active_rules: Sequence[str] | None,
        active_skills: Sequence[str] | None,
        *,
        now: str,
    ) -> None:
        if active_rules is None and active_skills is None:
            return
        cur_rules, cur_skills = self._resolve_channel_library_selection(channel_id)
        next_rules = (
            list(dict.fromkeys(r.strip() for r in active_rules if r.strip()))
            if active_rules is not None
            else list(cur_rules)
        )
        next_skills = (
            list(dict.fromkeys(s.strip() for s in active_skills if s.strip()))
            if active_skills is not None
            else list(cur_skills)
        )
        self._repo.append_event(
            channel_id=channel_id,
            task_id=task_id,
            event_type="channel_library_config",
            payload={"active_rules": next_rules, "active_skills": next_skills},
            now=now,
        )

    def _append_attachment_markers(
        self,
        text: str,
        attachments: Sequence[str] | None,
    ) -> str:
        if not attachments:
            return text
        lines: list[str] = []
        seen: set[str] = set()
        for raw_path in attachments:
            cleaned = raw_path.strip()
            if not cleaned:
                continue
            resolved = resolve_workspace_path(
                self._workspace.root_dir,
                cleaned,
                allow_root=False,
                forbid_state_db=True,
            )
            if not resolved.exists() or not resolved.is_file():
                raise VisionError(f"Attached image not found: '{cleaned}'.")
            posix_path = to_posix_rel(self._workspace.root_dir, resolved)
            if posix_path in seen:
                continue
            seen.add(posix_path)
            lines.append(f"[Image: {posix_path}]")
        if not lines:
            return text
        base = text.strip() or "Please inspect the attached image(s)."
        return f"{base}\n\n" + "\n".join(lines)

    def _collect_active_images(self, messages: list[Message]) -> list[ImageAttachment]:
        ordered_paths: list[str] = []
        for msg in messages:
            for path in extract_image_paths_from_message(msg.content):
                if path in ordered_paths:
                    ordered_paths.remove(path)
                ordered_paths.append(path)
        active_paths = ordered_paths[-MAX_IMAGES_PER_TURN:]
        images: list[ImageAttachment] = []
        for rel_path in active_paths:
            try:
                images.append(load_image_for_vision(self._workspace.root_dir, rel_path))
            except (ToolSecurityError, ToolExecutionError, VisionError, OSError):
                continue
        return images

    def create_request(
        self,
        request_text: str,
        *,
        command_id: str | None = None,
        model_override: str | None = None,
        active_rules: Sequence[str] | None = None,
        active_skills: Sequence[str] | None = None,
        attachments: Sequence[str] | None = None,
    ) -> tuple[Channel, Task]:
        """Reconcile interrupted state and create a channel + root task."""
        now = self._now_fn()
        reconcile_on_startup(self._repo, now=now)

        prepared_text = self._append_attachment_markers(request_text, attachments)
        route = route_human_message(
            prepared_text,
            valid_agent_ids=self._workspace.agent_ids(),
            lead_agent_id=self._workspace.lead_agent_id,
        )
        channel_id = f"ch-{self._id_fn()}"
        root_task_id = f"task-{self._id_fn()}"
        message_id = f"msg-{self._id_fn()}"
        effective_command_id = command_id if command_id is not None else f"cmd-{self._id_fn()}"
        normalized_override = (
            model_override.strip() if model_override and model_override.strip() else None
        )

        channel, root_task, _ = self._repo.create_channel_with_root_task(
            channel_id=channel_id,
            workspace_name=self._workspace.name,
            lead_agent_id=self._workspace.lead_agent_id,
            task_id=root_task_id,
            owner_agent_id=route.target_agent_id,
            human_message_id=message_id,
            human_content=route.cleaned_content,
            command_id=effective_command_id,
            isolation_path=f"outputs/{root_task_id}",
            model_override=normalized_override,
            now=now,
        )
        self._record_library_selection(
            channel.id,
            root_task.id,
            active_rules,
            active_skills,
            now=now,
        )
        self._emit(
            f"Started channel {channel.id} / task {root_task.id} "
            f"routed to '{root_task.owner_agent_id}' ({route.reason})."
        )
        self._notify()
        return channel, root_task

    def create_followup_request(
        self,
        channel_id: str,
        request_text: str,
        *,
        command_id: str | None = None,
        model_override: str | None = None,
        active_rules: Sequence[str] | None = None,
        active_skills: Sequence[str] | None = None,
        attachments: Sequence[str] | None = None,
    ) -> tuple[Channel, Task]:
        """Append a follow-up root task and human message inside an existing channel."""
        now = self._now_fn()
        reconcile_on_startup(self._repo, now=now)

        prepared_text = self._append_attachment_markers(request_text, attachments)
        route = route_human_message(
            prepared_text,
            valid_agent_ids=self._workspace.agent_ids(),
            lead_agent_id=self._workspace.lead_agent_id,
        )
        task_id = f"task-{self._id_fn()}"
        message_id = f"msg-{self._id_fn()}"
        effective_command_id = command_id if command_id is not None else f"cmd-{self._id_fn()}"
        normalized_override = (
            model_override.strip() if model_override and model_override.strip() else None
        )

        channel, task, _ = self._repo.append_followup_task(
            channel_id=channel_id,
            task_id=task_id,
            owner_agent_id=route.target_agent_id,
            human_message_id=message_id,
            human_content=route.cleaned_content,
            command_id=effective_command_id,
            isolation_path=f"outputs/{task_id}",
            model_override=normalized_override,
            now=now,
        )
        self._record_library_selection(
            channel.id,
            task.id,
            active_rules,
            active_skills,
            now=now,
        )
        self._emit(
            f"Queued follow-up task {task.id} in channel {channel.id} "
            f"routed to '{task.owner_agent_id}' ({route.reason})."
        )
        self._notify()
        return channel, task

    async def run_channel(
        self,
        channel_id: str,
        root_task_id: str,
        *,
        cancel_event: asyncio.Event | None = None,
    ) -> RunOutcome:
        """Drive an existing channel's queued tasks and approval gates to rest."""
        event = cancel_event if cancel_event is not None else asyncio.Event()
        return await self._run_channel(channel_id, root_task_id, event)

    async def start_request(
        self,
        request_text: str,
        *,
        command_id: str | None = None,
        model_override: str | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> RunOutcome:
        """Create a new channel and root task for a human request and run it."""
        channel, root_task = self.create_request(
            request_text,
            command_id=command_id,
            model_override=model_override,
        )
        return await self.run_channel(channel.id, root_task.id, cancel_event=cancel_event)

    async def resume_task(
        self,
        task_id: str,
        *,
        cancel_event: asyncio.Event | None = None,
    ) -> RunOutcome:
        """Reconcile interrupted state and resume a paused or awaiting-approval task."""
        now = self._now_fn()
        reconcile_on_startup(self._repo, now=now)

        task = self._repo.get_task(task_id)
        if task is None:
            raise ValueError(f"Task '{task_id}' not found.")

        root_task_id = self._repo.find_root_task_id(task_id)
        if task.status is TaskStatus.PAUSED:
            self._repo.update_task_state(
                task_id,
                status=TaskStatus.QUEUED,
                clear_last_error=True,
                event_type="task_resumed",
                event_payload={"resumed_task_id": task_id},
                now=now,
            )
            self._emit(f"Resumed paused task {task_id}.")
            self._notify()

        return await self.run_channel(task.channel_id, root_task_id, cancel_event=cancel_event)

    def _effective_limits(self, task: Task) -> WorkspaceLimits:
        base = self._workspace.limits
        bonus = 0
        for approval in self._repo.list_approvals_for_task(task.id):
            if (
                approval.action_kind is ApprovalActionKind.LIMIT_REACHED
                and approval.status is ApprovalStatus.APPROVED
                and approval.feedback is not None
                and approval.feedback.startswith("extend:")
            ):
                suffix = approval.feedback.removeprefix("extend:").strip()
                try:
                    amount = int(suffix)
                except ValueError:
                    continue
                if amount > 0:
                    bonus += amount
        if bonus == 0:
            return base
        return WorkspaceLimits(
            max_turns_per_task=base.max_turns_per_task + bonus,
            max_hops_per_request=base.max_hops_per_request + bonus,
            packet_char_budget=base.packet_char_budget,
            turn_timeout_seconds=base.turn_timeout_seconds,
        )

    async def _run_channel(
        self,
        channel_id: str,
        root_task_id: str,
        cancel_event: asyncio.Event,
    ) -> RunOutcome:
        written_artifacts: list[Path] = []
        channel = self._repo.get_channel(channel_id)
        if channel is None:
            raise ValueError(f"Channel '{channel_id}' not found.")

        while not cancel_event.is_set():
            pending = self._repo.list_pending_approvals(channel_id)
            if pending:
                approval = pending[0]
                task = self._repo.get_task(approval.task_id)
                if task is None:
                    self._repo.resolve_approval(
                        approval.id,
                        status=ApprovalStatus.CANCELLED,
                        feedback=None,
                        next_task_status=TaskStatus.CANCELLED,
                        now=self._now_fn(),
                    )
                    self._notify()
                    continue
                await self._handle_approval(approval, task, root_task_id, written_artifacts)
                self._notify()
                continue

            claimed = self._repo.claim_next_queued_task(channel_id, now=self._now_fn())
            if claimed is None:
                break

            self._notify()
            await self._execute_claimed_task(channel, claimed, root_task_id, cancel_event)
            self._notify()

        root_after = self._repo.get_task(root_task_id)
        if root_after is None:
            raise RuntimeError(f"Root task '{root_task_id}' disappeared during execution.")

        return RunOutcome(
            channel_id=channel_id,
            root_task_id=root_task_id,
            status=root_after.status,
            written_artifacts=tuple(written_artifacts),
            last_error=root_after.last_error,
        )

    def _pause_for_error(self, task: Task, error: TurnError) -> None:
        now = self._now_fn()
        self._repo.update_task_state(
            task.id,
            status=TaskStatus.PAUSED,
            attempts=task.attempts + 1,
            last_error=error.message,
            event_type="task_paused",
            event_payload={"error_kind": error.kind.value, "error": error.message},
            now=now,
        )
        self._emit(f"Paused task {task.id} ({error.kind.value}): {error.message}")

    async def _invoke_and_parse(
        self,
        *,
        channel: Channel,
        task: Task,
        root_task_id: str,
        cancel_event: asyncio.Event,
    ) -> AgentOutput | None:
        agent_map = self._workspace.agent_map()
        agent = agent_map.get(task.owner_agent_id)
        if agent is None:
            self._pause_for_error(
                task,
                TurnError(
                    kind=AdapterErrorKind.PROVIDER_ERROR,
                    message=f"Agent '{task.owner_agent_id}' is not configured in workspace.",
                ),
            )
            return None

        teammates = list(self._workspace.agents)
        messages = self._repo.list_messages(channel.id)
        active_images = self._collect_active_images(messages)
        valid_ids = self._workspace.agent_ids()
        sel_rules, sel_skills = self._resolve_channel_library_selection(channel.id)
        active_rule_docs, active_skill_docs, available_skills = resolve_active_library_docs(
            self._workspace.root_dir,
            sel_rules,
            sel_skills,
        )

        repair_feedback: str | None = None
        for attempt in range(2):
            packet = build_context_packet(
                channel=channel,
                task=task,
                agent=agent,
                teammates=teammates,
                messages=messages,
                limits=self._effective_limits(task),
                repair_feedback=repair_feedback,
                tools_enabled=self._workspace.tools.enabled,
                active_rules=active_rule_docs,
                active_skills=active_skill_docs,
                available_skills=available_skills,
                images=active_images,
            )
            self._repo.append_event(
                channel_id=channel.id,
                task_id=task.id,
                event_type="agent_thinking",
                payload={
                    "agent_id": agent.id,
                    "model": task.model_override or agent.model,
                    "turn": task.turn_count + 1,
                    "attempt": attempt + 1,
                    "reason": "repair_retry" if attempt == 1 else "turn",
                },
                now=self._now_fn(),
            )
            self._notify()
            self._emit(
                f"Turn {task.turn_count + 1} for '{agent.id}' on task {task.id}"
                + (" (repair retry)" if attempt == 1 else "")
                + "..."
            )
            if (
                self._on_stream_chunk is not None
                and self._adapter.capabilities().streaming
                and isinstance(self._adapter, StreamingWorkerAdapter)
            ):
                stream_cb = self._on_stream_chunk
                end_cb = self._on_stream_end
                try:
                    result = await self._adapter.run_turn_streaming(
                        packet,
                        cancel_event,
                        on_chunk=lambda delta: stream_cb(
                            channel.id,
                            task.id,
                            agent.id,
                            packet.model,
                            delta,
                        ),
                    )
                finally:
                    if end_cb is not None:
                        end_cb(channel.id)
            else:
                result = await self._adapter.run_turn(packet, cancel_event)
            if not result.ok or result.raw_text is None:
                err = result.error or TurnError(
                    kind=AdapterErrorKind.PROVIDER_ERROR,
                    message="Adapter returned empty response without error details.",
                )
                if err.kind is AdapterErrorKind.CANCELLED:
                    self._repo.cancel_task_tree(root_task_id, now=self._now_fn())
                    self._emit(f"Cancelled task tree {root_task_id}.")
                else:
                    self._pause_for_error(task, err)
                return None

            if result.usage is not None and (
                result.usage.prompt_tokens > 0
                or result.usage.completion_tokens > 0
                or result.usage.total_tokens > 0
            ):
                p_tok = result.usage.prompt_tokens
                c_tok = result.usage.completion_tokens
                t_tok = result.usage.total_tokens or (p_tok + c_tok)
                estimated = False
            else:
                p_tok = max(1, (packet.char_count + 3) // 4)
                c_tok = max(1, (len(result.raw_text) + 3) // 4)
                t_tok = p_tok + c_tok
                estimated = True

            self._repo.append_event(
                channel_id=channel.id,
                task_id=task.id,
                event_type="token_usage",
                payload={
                    "agent_id": agent.id,
                    "model": packet.model,
                    "prompt_tokens": p_tok,
                    "completion_tokens": c_tok,
                    "total_tokens": t_tok,
                    "estimated": estimated,
                    "context_chars": packet.char_count,
                    "omitted_messages": packet.omitted_messages,
                },
                now=self._now_fn(),
            )
            self._notify()

            try:
                return parse_agent_output(
                    result.raw_text,
                    sender_id=agent.id,
                    valid_agent_ids=valid_ids,
                )
            except AgentOutputError as exc:
                if attempt == 0:
                    repair_feedback = exc.detail
                    self._emit(f"Invalid JSON from '{agent.id}'; retrying once with repair prompt.")
                    continue
                self._pause_for_error(
                    task,
                    TurnError(
                        kind=AdapterErrorKind.INVALID_OUTPUT,
                        message=f"invalid_output: {exc.detail}",
                    ),
                )
                return None

        return None

    def _tool_step_count(self, channel_id: str, task_id: str) -> int:
        events = self._repo.list_events(channel_id)
        return sum(1 for ev in events if ev.task_id == task_id and ev.type == "tool_step")

    def _tool_step_limit(self, task: Task) -> int:
        base = self._workspace.tools.max_tool_steps_per_turn
        bonus = 0
        for approval in self._repo.list_approvals_for_task(task.id):
            if (
                approval.action_kind is ApprovalActionKind.LIMIT_REACHED
                and approval.status is ApprovalStatus.APPROVED
                and approval.feedback is not None
                and approval.feedback.startswith("extend:")
            ):
                suffix = approval.feedback.removeprefix("extend:").strip()
                try:
                    amount = int(suffix)
                except ValueError:
                    continue
                if amount > 0:
                    bonus += amount
        return base + bonus

    def _record_tool_result(
        self,
        channel_id: str,
        task_id: str,
        result: ToolExecResult,
    ) -> None:
        now = self._now_fn()
        self._repo.append_event(
            channel_id=channel_id,
            task_id=task_id,
            event_type="tool_call_executed",
            payload={
                "tool": result.tool,
                "ok": result.ok,
                "summary": result.summary,
                "output": result.output,
                "diff": result.diff,
                "exit_code": result.exit_code,
            },
            now=now,
        )
        self._repo.append_message(
            message_id=f"msg-{self._id_fn()}",
            channel_id=channel_id,
            task_id=task_id,
            author_kind=AuthorKind.SYSTEM,
            author_id="system",
            content=_format_tool_message(result),
            command_id=f"toolres-{self._id_fn()}",
            now=now,
        )

    async def _process_tool_calls(
        self,
        channel_id: str,
        task: Task,
        calls: list[ToolCallOutput],
        cancel_event: asyncio.Event,
    ) -> bool:
        """Process calls sequentially; returns True when paused for human approval."""
        for idx, call in enumerate(calls):
            now = self._now_fn()
            self._repo.append_event(
                channel_id=channel_id,
                task_id=task.id,
                event_type="tool_call_requested",
                payload={"tool": call.tool, "args": call.args},
                now=now,
            )
            self._notify()
            mode = evaluate_tool_permission(call.tool, self._workspace.tools)
            if mode is ToolPermissionMode.DENY:
                self._repo.append_event(
                    channel_id=channel_id,
                    task_id=task.id,
                    event_type="tool_call_denied",
                    payload={
                        "tool": call.tool,
                        "args": call.args,
                        "reason": "Blocked by workspace tool policy.",
                    },
                    now=now,
                )
                self._repo.append_message(
                    message_id=f"msg-{self._id_fn()}",
                    channel_id=channel_id,
                    task_id=task.id,
                    author_kind=AuthorKind.SYSTEM,
                    author_id="system",
                    content=(
                        f"[Tool: {call.tool} · DENIED] Blocked by workspace tool policy "
                        "(mode: deny)."
                    ),
                    command_id=f"tooldeny-{self._id_fn()}",
                    now=now,
                )
                continue

            if mode is ToolPermissionMode.AUTO:
                result = await self._tool_executor.execute(call, cancel_event=cancel_event)
                self._record_tool_result(channel_id, task.id, result)
                self._notify()
                continue

            # ASK: validate & compute diff/command preview before pausing for human approval.
            try:
                preview = self._tool_executor.prepare_preview(call)
            except (ToolSecurityError, ToolExecutionError) as exc:
                self._record_tool_result(
                    channel_id,
                    task.id,
                    ToolExecResult(
                        ok=False,
                        tool=call.tool,
                        summary=f"Tool error: {exc}",
                        output=str(exc),
                    ),
                )
                self._notify()
                continue

            remaining = [{"tool": item.tool, "args": item.args} for item in calls[idx + 1 :]]
            self._repo.create_approval(
                approval_id=f"apr-{self._id_fn()}",
                task_id=task.id,
                agent_id=task.owner_agent_id,
                action_kind=ApprovalActionKind.TOOL_EXEC,
                summary=preview.summary,
                payload={
                    "tool": call.tool,
                    "args": call.args,
                    "category": preview.category.value,
                    "path": preview.path,
                    "diff": preview.diff,
                    "command": preview.command,
                    "cwd": preview.cwd,
                    "remaining_calls": remaining,
                },
                now=now,
            )
            self._emit(f"Approval gate (tool_exec: {call.tool}) triggered on task {task.id}.")
            return True

        return False

    async def _execute_claimed_task(
        self,
        channel: Channel,
        task: Task,
        root_task_id: str,
        cancel_event: asyncio.Event,
    ) -> None:
        now = self._now_fn()
        limits = self._effective_limits(task)
        limit_check = check_limits(
            turn_count=task.turn_count,
            hop_count=task.hop_count,
            limits=limits,
        )
        gate_limit = evaluate_approval_gate(
            action=None,
            approval_on=set(self._workspace.approval_on),
            limit_check=limit_check,
        )
        if gate_limit.requires_approval:
            self._repo.create_approval(
                approval_id=f"apr-{self._id_fn()}",
                task_id=task.id,
                agent_id=task.owner_agent_id,
                action_kind=ApprovalActionKind.LIMIT_REACHED,
                summary=gate_limit.reason or "Task execution limit reached.",
                payload={"turn_count": task.turn_count, "hop_count": task.hop_count},
                now=now,
            )
            self._emit(f"Approval gate (limit_reached) triggered on task {task.id}.")
            return

        output = await self._invoke_and_parse(
            channel=channel,
            task=task,
            root_task_id=root_task_id,
            cancel_event=cancel_event,
        )
        if output is None:
            return

        if output.action is AgentAction.TOOL:
            step_num = self._tool_step_count(channel.id, task.id) + 1
            step_limit = self._tool_step_limit(task)
            now = self._now_fn()
            if step_num > step_limit:
                self._repo.create_approval(
                    approval_id=f"apr-{self._id_fn()}",
                    task_id=task.id,
                    agent_id=task.owner_agent_id,
                    action_kind=ApprovalActionKind.LIMIT_REACHED,
                    summary=f"Tool step limit reached ({step_limit} steps).",
                    payload={
                        "turn_count": task.turn_count,
                        "hop_count": task.hop_count,
                        "tool_steps": step_num - 1,
                    },
                    now=now,
                )
                return

            self._repo.append_event(
                channel_id=channel.id,
                task_id=task.id,
                event_type="tool_step",
                payload={"step": step_num, "count": len(output.tool_calls)},
                now=now,
            )
            self._repo.append_message(
                message_id=f"msg-{self._id_fn()}",
                channel_id=channel.id,
                task_id=task.id,
                author_kind=AuthorKind.AGENT,
                author_id=task.owner_agent_id,
                content=output.reply,
                command_id=f"{task.id}:toolstep:{step_num}",
                now=now,
            )
            paused = await self._process_tool_calls(
                channel.id,
                task,
                output.tool_calls,
                cancel_event,
            )
            if not paused:
                self._repo.update_task_state(
                    task.id,
                    status=TaskStatus.QUEUED,
                    clear_last_error=True,
                    now=self._now_fn(),
                )
            return

        next_turn = task.turn_count + 1
        now = self._now_fn()
        self._repo.append_message(
            message_id=f"msg-{self._id_fn()}",
            channel_id=channel.id,
            task_id=task.id,
            author_kind=AuthorKind.AGENT,
            author_id=task.owner_agent_id,
            content=output.reply,
            command_id=f"{task.id}:turn:{next_turn}",
            now=now,
        )

        parent_owner_id: str | None = None
        if task.parent_task_id is not None:
            parent_task = self._repo.get_task(task.parent_task_id)
            if parent_task is not None:
                parent_owner_id = parent_task.owner_agent_id

        try:
            decision = route_agent_action(
                output,
                sender_id=task.owner_agent_id,
                task_owner_id=task.owner_agent_id,
                parent_owner_id=parent_owner_id,
                valid_agent_ids=self._workspace.agent_ids(),
            )
        except ValueError as exc:
            self._pause_for_error(
                task,
                TurnError(kind=AdapterErrorKind.INVALID_OUTPUT, message=f"routing_error: {exc}"),
            )
            return

        gate = evaluate_approval_gate(
            action=_effective_action(decision.kind),
            approval_on=set(self._workspace.approval_on),
            limit_check=LimitCheckResult(exceeded=False, reason=None),
        )

        if decision.kind == "ask_human":
            self._repo.update_task_state(
                task.id,
                status=TaskStatus.RUNNING,
                turn_count=next_turn,
                clear_last_error=True,
                now=now,
            )
            self._repo.create_approval(
                approval_id=f"apr-{self._id_fn()}",
                task_id=task.id,
                agent_id=task.owner_agent_id,
                action_kind=ApprovalActionKind.ASK_HUMAN,
                summary=output.reply,
                payload={"question": output.reply, "agent_id": task.owner_agent_id},
                now=now,
            )
            self._emit(
                f"Agent '{task.owner_agent_id}' asked the human a question on task {task.id}."
            )
            return

        if decision.kind == "propose_final":
            self._repo.update_task_state(
                task.id,
                status=TaskStatus.RUNNING,
                turn_count=next_turn,
                clear_last_error=True,
                now=now,
            )
            if gate.requires_approval:
                self._repo.create_approval(
                    approval_id=f"apr-{self._id_fn()}",
                    task_id=task.id,
                    agent_id=task.owner_agent_id,
                    action_kind=ApprovalActionKind.FINALIZE,
                    summary=output.reply,
                    payload={
                        "artifacts": [
                            {"name": a.name, "content": a.content} for a in output.artifacts
                        ]
                    },
                    now=now,
                )
                return

            proposals = [ArtifactProposal(name=a.name, content=a.content) for a in output.artifacts]
            try:
                write_approved_artifacts(self._workspace.root_dir, task.id, proposals)
            except IsolationError as exc:
                self._pause_for_error(
                    task,
                    TurnError(
                        kind=AdapterErrorKind.INVALID_OUTPUT,
                        message=f"isolation_error: {exc}",
                    ),
                )
                return
            self._repo.update_task_state(
                task.id,
                status=TaskStatus.COMPLETED,
                turn_count=next_turn,
                event_type="task_completed",
                now=now,
            )
            return

        if decision.kind == "assign_subtask" and decision.target_agent_id is not None:
            self._repo.update_task_state(
                task.id,
                status=TaskStatus.RUNNING,
                turn_count=next_turn,
                clear_last_error=True,
                now=now,
            )
            if gate.requires_approval:
                self._repo.create_approval(
                    approval_id=f"apr-{self._id_fn()}",
                    task_id=task.id,
                    agent_id=task.owner_agent_id,
                    action_kind=ApprovalActionKind.HANDOFF,
                    summary=f"Assign subtask to '{decision.target_agent_id}': {output.reply}",
                    payload={"action": "assign", "target": decision.target_agent_id},
                    now=now,
                )
                return
            self._repo.create_subtask(
                subtask_id=f"task-{self._id_fn()}",
                parent_task_id=task.id,
                channel_id=channel.id,
                owner_agent_id=decision.target_agent_id,
                hop_count=task.hop_count + 1,
                now=now,
            )
            return

        if decision.kind == "transfer_owner" and decision.target_agent_id is not None:
            if gate.requires_approval:
                self._repo.update_task_state(
                    task.id,
                    status=TaskStatus.RUNNING,
                    turn_count=next_turn,
                    clear_last_error=True,
                    now=now,
                )
                self._repo.create_approval(
                    approval_id=f"apr-{self._id_fn()}",
                    task_id=task.id,
                    agent_id=task.owner_agent_id,
                    action_kind=ApprovalActionKind.HANDOFF,
                    summary=f"Transfer task to '{decision.target_agent_id}': {output.reply}",
                    payload={"action": "transfer", "target": decision.target_agent_id},
                    now=now,
                )
                return
            self._repo.update_task_state(
                task.id,
                status=TaskStatus.QUEUED,
                owner_agent_id=decision.target_agent_id,
                turn_count=next_turn,
                hop_count=task.hop_count + 1,
                clear_last_error=True,
                event_type="task_transferred",
                event_payload={"target": decision.target_agent_id},
                now=now,
            )
            return

        # reply_to_parent
        self._repo.update_task_state(
            task.id,
            status=TaskStatus.COMPLETED,
            turn_count=next_turn,
            clear_last_error=True,
            event_type="subtask_completed",
            now=now,
        )
        if task.parent_task_id is not None:
            self._repo.update_task_state(
                task.parent_task_id,
                status=TaskStatus.QUEUED,
                event_type="parent_requeued",
                event_payload={"completed_subtask_id": task.id},
                now=now,
            )

    async def _handle_approval(
        self,
        approval: Approval,
        task: Task,
        root_task_id: str,
        written_artifacts: list[Path],
    ) -> None:
        raw_decision = self._approval_handler(approval, task)
        if inspect.isawaitable(raw_decision):
            decision = await raw_decision
        else:
            decision = raw_decision
        now = self._now_fn()

        if decision.choice == "cancel":
            self._repo.cancel_task_tree(root_task_id, now=now)
            self._emit(f"Cancelled task tree {root_task_id} at approval gate {approval.id}.")
            return

        if approval.action_kind is ApprovalActionKind.TOOL_EXEC:
            call, remaining = _extract_tool_exec_payload(approval.payload_json)
            if decision.choice == "approve":
                if call is None:
                    self._repo.resolve_approval(
                        approval.id,
                        status=ApprovalStatus.REJECTED,
                        feedback="Invalid tool_exec approval payload.",
                        next_task_status=TaskStatus.PAUSED,
                        now=now,
                    )
                    return
                self._repo.append_event(
                    channel_id=task.channel_id,
                    task_id=task.id,
                    event_type="tool_call_approved",
                    payload={"tool": call.tool, "args": call.args},
                    now=now,
                )
                result = await self._tool_executor.execute(call)
                self._record_tool_result(task.channel_id, task.id, result)
                self._repo.resolve_approval(
                    approval.id,
                    status=ApprovalStatus.APPROVED,
                    feedback=decision.feedback,
                    next_task_status=TaskStatus.QUEUED,
                    now=self._now_fn(),
                )
                self._emit(f"Approved and executed tool '{call.tool}' on task {task.id}.")
                if remaining:
                    await self._process_tool_calls(
                        task.channel_id,
                        task,
                        remaining,
                        asyncio.Event(),
                    )
                return

            denied_tool = call.tool if call is not None else "unknown"
            self._repo.append_event(
                channel_id=task.channel_id,
                task_id=task.id,
                event_type="tool_call_denied",
                payload={
                    "tool": denied_tool,
                    "args": call.args if call is not None else {},
                    "reason": decision.feedback or "Rejected by human.",
                },
                now=now,
            )
            self._repo.resolve_approval(
                approval.id,
                status=ApprovalStatus.REJECTED,
                feedback=decision.feedback,
                next_task_status=TaskStatus.QUEUED,
                now=now,
            )
            self._repo.append_message(
                message_id=f"msg-{self._id_fn()}",
                channel_id=task.channel_id,
                task_id=task.id,
                author_kind=AuthorKind.SYSTEM,
                author_id="system",
                content=f"[Tool: {denied_tool} · REJECTED] Tool call was rejected by the human.",
                command_id=f"toolrej-{approval.id}",
                now=now,
            )
            if decision.feedback and decision.feedback.strip():
                self._repo.append_message(
                    message_id=f"msg-{self._id_fn()}",
                    channel_id=task.channel_id,
                    task_id=task.id,
                    author_kind=AuthorKind.HUMAN,
                    author_id="human",
                    content=decision.feedback.strip(),
                    command_id=f"approval-feedback:{approval.id}",
                    now=now,
                )
            self._emit(f"Rejected tool '{denied_tool}' on task {task.id}; queued next step.")
            return

        if approval.action_kind is ApprovalActionKind.ASK_HUMAN:
            self._repo.resolve_approval(
                approval.id,
                status=ApprovalStatus.APPROVED,
                feedback=decision.feedback,
                next_task_status=TaskStatus.QUEUED,
                now=now,
            )
            if decision.feedback and decision.feedback.strip():
                self._repo.append_message(
                    message_id=f"msg-{self._id_fn()}",
                    channel_id=task.channel_id,
                    task_id=task.id,
                    author_kind=AuthorKind.HUMAN,
                    author_id="human",
                    content=decision.feedback.strip(),
                    command_id=f"human-reply:{approval.id}",
                    now=now,
                )
            self._emit(f"Human answered question on task {task.id}; resuming discussion.")
            return

        if approval.action_kind is ApprovalActionKind.FINALIZE:
            if decision.choice == "approve":
                proposals = _extract_artifacts_from_payload(approval.payload_json)
                try:
                    paths = write_approved_artifacts(self._workspace.root_dir, task.id, proposals)
                except IsolationError as exc:
                    self._repo.resolve_approval(
                        approval.id,
                        status=ApprovalStatus.REJECTED,
                        feedback=f"isolation_error: {exc}",
                        next_task_status=TaskStatus.PAUSED,
                        now=now,
                    )
                    self._pause_for_error(
                        task,
                        TurnError(
                            kind=AdapterErrorKind.INVALID_OUTPUT,
                            message=f"isolation_error: {exc}",
                        ),
                    )
                    return
                written_artifacts.extend(paths)
                self._repo.resolve_approval(
                    approval.id,
                    status=ApprovalStatus.APPROVED,
                    feedback=decision.feedback,
                    next_task_status=TaskStatus.COMPLETED,
                    now=now,
                )
                self._emit(f"Approved final deliverable for task {task.id}.")
                return

            # reject (with optional revision feedback)
            self._repo.resolve_approval(
                approval.id,
                status=ApprovalStatus.REJECTED,
                feedback=decision.feedback,
                next_task_status=TaskStatus.QUEUED,
                now=now,
            )
            if decision.feedback and decision.feedback.strip():
                self._repo.append_message(
                    message_id=f"msg-{self._id_fn()}",
                    channel_id=task.channel_id,
                    task_id=task.id,
                    author_kind=AuthorKind.HUMAN,
                    author_id="human",
                    content=decision.feedback.strip(),
                    command_id=f"approval-feedback:{approval.id}",
                    now=now,
                )
            self._emit(f"Rejected final deliverable for task {task.id}; queued revision turn.")
            return

        if approval.action_kind is ApprovalActionKind.HANDOFF:
            if decision.choice == "approve":
                action, target = _extract_handoff_payload(approval.payload_json)
                if target is None or target not in self._workspace.agent_ids():
                    self._repo.resolve_approval(
                        approval.id,
                        status=ApprovalStatus.REJECTED,
                        feedback="Invalid handoff target.",
                        next_task_status=TaskStatus.PAUSED,
                        now=now,
                    )
                    return
                if action == "assign":
                    self._repo.resolve_approval(
                        approval.id,
                        status=ApprovalStatus.APPROVED,
                        feedback=decision.feedback,
                        next_task_status=TaskStatus.WAITING_SUBTASK,
                        now=now,
                    )
                    self._repo.create_subtask(
                        subtask_id=f"task-{self._id_fn()}",
                        parent_task_id=task.id,
                        channel_id=task.channel_id,
                        owner_agent_id=target,
                        hop_count=task.hop_count + 1,
                        now=now,
                    )
                    return
                # transfer
                self._repo.resolve_approval(
                    approval.id,
                    status=ApprovalStatus.APPROVED,
                    feedback=decision.feedback,
                    next_task_status=TaskStatus.QUEUED,
                    now=now,
                )
                self._repo.update_task_state(
                    task.id,
                    status=TaskStatus.QUEUED,
                    owner_agent_id=target,
                    hop_count=task.hop_count + 1,
                    event_type="task_transferred",
                    event_payload={"target": target},
                    now=now,
                )
                return

            self._repo.resolve_approval(
                approval.id,
                status=ApprovalStatus.REJECTED,
                feedback=decision.feedback,
                next_task_status=TaskStatus.QUEUED,
                now=now,
            )
            if decision.feedback and decision.feedback.strip():
                self._repo.append_message(
                    message_id=f"msg-{self._id_fn()}",
                    channel_id=task.channel_id,
                    task_id=task.id,
                    author_kind=AuthorKind.HUMAN,
                    author_id="human",
                    content=decision.feedback.strip(),
                    command_id=f"approval-feedback:{approval.id}",
                    now=now,
                )
            return

        # LIMIT_REACHED
        if decision.choice in {"extend", "approve"}:
            extra = max(decision.extra_turns, 1)
            self._repo.resolve_approval(
                approval.id,
                status=ApprovalStatus.APPROVED,
                feedback=f"extend:{extra}",
                next_task_status=TaskStatus.QUEUED,
                now=now,
            )
            if decision.feedback and decision.feedback.strip():
                self._repo.append_message(
                    message_id=f"msg-{self._id_fn()}",
                    channel_id=task.channel_id,
                    task_id=task.id,
                    author_kind=AuthorKind.HUMAN,
                    author_id="human",
                    content=decision.feedback.strip(),
                    command_id=f"approval-feedback:{approval.id}",
                    now=now,
                )
            self._emit(f"Extended task {task.id} limit by +{extra} turns/hops.")
            return

        if decision.choice == "finalize_draft":
            self._repo.resolve_approval(
                approval.id,
                status=ApprovalStatus.APPROVED,
                feedback="finalize_draft",
                next_task_status=TaskStatus.COMPLETED,
                now=now,
            )
            self._emit(f"Finalized current draft for task {task.id}.")
            return

        self._repo.cancel_task_tree(root_task_id, now=now)
        self._emit(f"Cancelled task tree {root_task_id} at limit gate {approval.id}.")
