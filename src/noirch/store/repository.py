"""Atomic state + event repository backed by SQLite WAL."""

from __future__ import annotations

import json
import sqlite3
import uuid

from noirch.domain.models import (
    Approval,
    ApprovalActionKind,
    ApprovalStatus,
    AuthorKind,
    Channel,
    ChannelStatus,
    EventRecord,
    Message,
    Task,
    TaskStatus,
)
from noirch.store.db import immediate_transaction

_TERMINAL_TASK_STATUSES: tuple[str, ...] = (
    TaskStatus.COMPLETED.value,
    TaskStatus.CANCELLED.value,
    TaskStatus.FAILED.value,
)


def _row_to_channel(row: sqlite3.Row) -> Channel:
    return Channel(
        id=str(row["id"]),
        workspace_name=str(row["workspace_name"]),
        lead_agent_id=str(row["lead_agent_id"]),
        status=ChannelStatus(str(row["status"])),
        created_at=str(row["created_at"]),
    )


def _row_to_task(row: sqlite3.Row) -> Task:
    parent = row["parent_task_id"]
    last_error = row["last_error"]
    isolation_path = row["isolation_path"]
    model_override = row["model_override"] if "model_override" in row.keys() else None
    return Task(
        id=str(row["id"]),
        channel_id=str(row["channel_id"]),
        parent_task_id=str(parent) if parent is not None else None,
        owner_agent_id=str(row["owner_agent_id"]),
        status=TaskStatus(str(row["status"])),
        turn_count=int(row["turn_count"]),
        hop_count=int(row["hop_count"]),
        attempts=int(row["attempts"]),
        last_error=str(last_error) if last_error is not None else None,
        isolation_path=str(isolation_path) if isolation_path is not None else None,
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        model_override=str(model_override) if model_override is not None else None,
    )


def _row_to_message(row: sqlite3.Row) -> Message:
    task_id = row["task_id"]
    reply_to_id = row["reply_to_id"]
    command_id = row["command_id"]
    return Message(
        id=str(row["id"]),
        channel_id=str(row["channel_id"]),
        task_id=str(task_id) if task_id is not None else None,
        author_kind=AuthorKind(str(row["author_kind"])),
        author_id=str(row["author_id"]),
        reply_to_id=str(reply_to_id) if reply_to_id is not None else None,
        content=str(row["content"]),
        command_id=str(command_id) if command_id is not None else None,
        created_at=str(row["created_at"]),
    )


def _row_to_approval(row: sqlite3.Row) -> Approval:
    feedback = row["feedback"]
    resolved_at = row["resolved_at"]
    return Approval(
        id=str(row["id"]),
        task_id=str(row["task_id"]),
        agent_id=str(row["agent_id"]),
        action_kind=ApprovalActionKind(str(row["action_kind"])),
        summary=str(row["summary"]),
        payload_json=str(row["payload_json"]),
        status=ApprovalStatus(str(row["status"])),
        feedback=str(feedback) if feedback is not None else None,
        created_at=str(row["created_at"]),
        resolved_at=str(resolved_at) if resolved_at is not None else None,
    )


def _row_to_event(row: sqlite3.Row) -> EventRecord:
    task_id = row["task_id"]
    return EventRecord(
        seq=int(row["seq"]),
        event_id=str(row["event_id"]),
        channel_id=str(row["channel_id"]),
        task_id=str(task_id) if task_id is not None else None,
        type=str(row["type"]),
        payload_json=str(row["payload_json"]),
        created_at=str(row["created_at"]),
    )


def _insert_event(
    cursor: sqlite3.Cursor,
    *,
    channel_id: str,
    task_id: str | None,
    event_type: str,
    payload: dict[str, object],
    created_at: str,
) -> None:
    cursor.execute(
        """
        INSERT INTO events (event_id, channel_id, task_id, type, payload_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            str(uuid.uuid4()),
            channel_id,
            task_id,
            event_type,
            json.dumps(payload, separators=(",", ":")),
            created_at,
        ),
    )


class StateRepository:
    """Commits orchestration state changes and audit events atomically."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def create_channel_with_root_task(
        self,
        *,
        channel_id: str,
        workspace_name: str,
        lead_agent_id: str,
        task_id: str,
        owner_agent_id: str,
        human_message_id: str,
        human_content: str,
        command_id: str,
        isolation_path: str | None,
        now: str,
        model_override: str | None = None,
    ) -> tuple[Channel, Task, Message]:
        """Create a channel, root task, and initial human message atomically.

        Idempotent on `command_id`: if a message with the same `command_id`
        already exists, returns the existing channel, task, and message.
        """
        with immediate_transaction(self._conn) as cursor:
            existing_msg = cursor.execute(
                "SELECT * FROM messages WHERE command_id = ?",
                (command_id,),
            ).fetchone()
            if existing_msg is not None:
                msg = _row_to_message(existing_msg)
                ch_row = cursor.execute(
                    "SELECT * FROM channels WHERE id = ?",
                    (msg.channel_id,),
                ).fetchone()
                t_row = cursor.execute(
                    "SELECT * FROM tasks WHERE id = ?",
                    (msg.task_id,),
                ).fetchone()
                if ch_row is None or t_row is None:
                    raise RuntimeError(f"Corrupt idempotent message record for '{command_id}'.")
                return _row_to_channel(ch_row), _row_to_task(t_row), msg

            cursor.execute(
                """
                INSERT INTO channels (id, workspace_name, lead_agent_id, status, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (channel_id, workspace_name, lead_agent_id, ChannelStatus.ACTIVE.value, now),
            )
            cursor.execute(
                """
                INSERT INTO tasks (
                    id, channel_id, parent_task_id, owner_agent_id, status,
                    turn_count, hop_count, attempts, last_error, isolation_path,
                    model_override, created_at, updated_at
                )
                VALUES (?, ?, NULL, ?, ?, 0, 0, 0, NULL, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    channel_id,
                    owner_agent_id,
                    TaskStatus.QUEUED.value,
                    isolation_path,
                    model_override,
                    now,
                    now,
                ),
            )
            cursor.execute(
                """
                INSERT INTO messages (
                    id, channel_id, task_id, author_kind, author_id,
                    reply_to_id, content, command_id, created_at
                )
                VALUES (?, ?, ?, ?, 'human', NULL, ?, ?, ?)
                """,
                (
                    human_message_id,
                    channel_id,
                    task_id,
                    AuthorKind.HUMAN.value,
                    human_content,
                    command_id,
                    now,
                ),
            )
            event_payload: dict[str, object] = {
                "workspace_name": workspace_name,
                "owner_agent_id": owner_agent_id,
                "command_id": command_id,
            }
            if model_override is not None:
                event_payload["model_override"] = model_override
            _insert_event(
                cursor,
                channel_id=channel_id,
                task_id=task_id,
                event_type="task_created",
                payload=event_payload,
                created_at=now,
            )

            ch_row = cursor.execute(
                "SELECT * FROM channels WHERE id = ?",
                (channel_id,),
            ).fetchone()
            t_row = cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            m_row = cursor.execute(
                "SELECT * FROM messages WHERE id = ?",
                (human_message_id,),
            ).fetchone()
            assert ch_row is not None and t_row is not None and m_row is not None
            return _row_to_channel(ch_row), _row_to_task(t_row), _row_to_message(m_row)

    def append_followup_task(
        self,
        *,
        channel_id: str,
        task_id: str,
        owner_agent_id: str,
        human_message_id: str,
        human_content: str,
        command_id: str,
        isolation_path: str | None,
        now: str,
        model_override: str | None = None,
    ) -> tuple[Channel, Task, Message]:
        """Append a follow-up root task and human message inside an existing channel."""
        with immediate_transaction(self._conn) as cursor:
            existing_msg = cursor.execute(
                "SELECT * FROM messages WHERE command_id = ?",
                (command_id,),
            ).fetchone()
            if existing_msg is not None:
                msg = _row_to_message(existing_msg)
                ch_row = cursor.execute(
                    "SELECT * FROM channels WHERE id = ?",
                    (msg.channel_id,),
                ).fetchone()
                t_row = cursor.execute(
                    "SELECT * FROM tasks WHERE id = ?",
                    (msg.task_id,),
                ).fetchone()
                if ch_row is None or t_row is None:
                    raise RuntimeError(f"Corrupt idempotent message record for '{command_id}'.")
                return _row_to_channel(ch_row), _row_to_task(t_row), msg

            ch_row = cursor.execute(
                "SELECT * FROM channels WHERE id = ?",
                (channel_id,),
            ).fetchone()
            if ch_row is None:
                raise KeyError(f"Channel '{channel_id}' not found.")

            active_task = cursor.execute(
                """
                SELECT 1 FROM tasks
                WHERE channel_id = ? AND status IN ('queued', 'running', 'waiting_approval')
                LIMIT 1
                """,
                (channel_id,),
            ).fetchone()
            pending_approval = cursor.execute(
                """
                SELECT 1 FROM approvals a
                JOIN tasks t ON t.id = a.task_id
                WHERE t.channel_id = ? AND a.status = ?
                LIMIT 1
                """,
                (channel_id, ApprovalStatus.PENDING.value),
            ).fetchone()
            if active_task is not None or pending_approval is not None:
                raise ValueError("Channel already has an active task or pending approval.")

            cursor.execute(
                "UPDATE channels SET status = ? WHERE id = ?",
                (ChannelStatus.ACTIVE.value, channel_id),
            )
            cursor.execute(
                """
                INSERT INTO tasks (
                    id, channel_id, parent_task_id, owner_agent_id, status,
                    turn_count, hop_count, attempts, last_error, isolation_path,
                    model_override, created_at, updated_at
                )
                VALUES (?, ?, NULL, ?, ?, 0, 0, 0, NULL, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    channel_id,
                    owner_agent_id,
                    TaskStatus.QUEUED.value,
                    isolation_path,
                    model_override,
                    now,
                    now,
                ),
            )
            cursor.execute(
                """
                INSERT INTO messages (
                    id, channel_id, task_id, author_kind, author_id,
                    reply_to_id, content, command_id, created_at
                )
                VALUES (?, ?, ?, ?, 'human', NULL, ?, ?, ?)
                """,
                (
                    human_message_id,
                    channel_id,
                    task_id,
                    AuthorKind.HUMAN.value,
                    human_content,
                    command_id,
                    now,
                ),
            )
            event_payload: dict[str, object] = {
                "followup": True,
                "owner_agent_id": owner_agent_id,
                "command_id": command_id,
            }
            if model_override is not None:
                event_payload["model_override"] = model_override
            _insert_event(
                cursor,
                channel_id=channel_id,
                task_id=task_id,
                event_type="task_created",
                payload=event_payload,
                created_at=now,
            )

            updated_ch = cursor.execute(
                "SELECT * FROM channels WHERE id = ?",
                (channel_id,),
            ).fetchone()
            t_row = cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            m_row = cursor.execute(
                "SELECT * FROM messages WHERE id = ?",
                (human_message_id,),
            ).fetchone()
            assert updated_ch is not None and t_row is not None and m_row is not None
            return _row_to_channel(updated_ch), _row_to_task(t_row), _row_to_message(m_row)

    def delete_channel(self, channel_id: str) -> bool:
        """Delete a channel and cascade its tasks, messages, approvals, and events."""
        with immediate_transaction(self._conn) as cursor:
            cursor.execute("DELETE FROM channels WHERE id = ?", (channel_id,))
            return cursor.rowcount == 1

    def claim_task(self, task_id: str, *, now: str) -> bool:
        """Atomically transition a `queued` task to `running`."""
        with immediate_transaction(self._conn) as cursor:
            cursor.execute(
                """
                UPDATE tasks
                SET status = ?, updated_at = ?
                WHERE id = ? AND status = ?
                """,
                (TaskStatus.RUNNING.value, now, task_id, TaskStatus.QUEUED.value),
            )
            if cursor.rowcount != 1:
                return False
            row = cursor.execute(
                "SELECT channel_id, owner_agent_id FROM tasks WHERE id = ?",
                (task_id,),
            ).fetchone()
            assert row is not None
            _insert_event(
                cursor,
                channel_id=str(row["channel_id"]),
                task_id=task_id,
                event_type="task_claimed",
                payload={"owner_agent_id": str(row["owner_agent_id"])},
                created_at=now,
            )
            return True

    def claim_next_queued_task(self, channel_id: str, *, now: str) -> Task | None:
        """Atomically claim the oldest `queued` task in a channel."""
        with immediate_transaction(self._conn) as cursor:
            row = cursor.execute(
                """
                SELECT * FROM tasks
                WHERE channel_id = ? AND status = ?
                ORDER BY created_at ASC, rowid ASC
                LIMIT 1
                """,
                (channel_id, TaskStatus.QUEUED.value),
            ).fetchone()
            if row is None:
                return None
            task_id = str(row["id"])
            cursor.execute(
                """
                UPDATE tasks
                SET status = ?, updated_at = ?
                WHERE id = ? AND status = ?
                """,
                (TaskStatus.RUNNING.value, now, task_id, TaskStatus.QUEUED.value),
            )
            if cursor.rowcount != 1:
                return None
            _insert_event(
                cursor,
                channel_id=channel_id,
                task_id=task_id,
                event_type="task_claimed",
                payload={"owner_agent_id": str(row["owner_agent_id"])},
                created_at=now,
            )
            updated = cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            assert updated is not None
            return _row_to_task(updated)

    def append_message(
        self,
        *,
        message_id: str,
        channel_id: str,
        task_id: str | None,
        author_kind: AuthorKind,
        author_id: str,
        content: str,
        command_id: str | None,
        reply_to_id: str | None = None,
        now: str,
    ) -> tuple[Message, bool]:
        """Append a message and event atomically; idempotent on `command_id`."""
        with immediate_transaction(self._conn) as cursor:
            if command_id is not None:
                existing = cursor.execute(
                    "SELECT * FROM messages WHERE command_id = ?",
                    (command_id,),
                ).fetchone()
                if existing is not None:
                    return _row_to_message(existing), False

            try:
                cursor.execute(
                    """
                    INSERT INTO messages (
                        id, channel_id, task_id, author_kind, author_id,
                        reply_to_id, content, command_id, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        message_id,
                        channel_id,
                        task_id,
                        author_kind.value,
                        author_id,
                        reply_to_id,
                        content,
                        command_id,
                        now,
                    ),
                )
            except sqlite3.IntegrityError:
                if command_id is None:
                    raise
                existing = cursor.execute(
                    "SELECT * FROM messages WHERE command_id = ?",
                    (command_id,),
                ).fetchone()
                if existing is None:
                    raise
                return _row_to_message(existing), False

            _insert_event(
                cursor,
                channel_id=channel_id,
                task_id=task_id,
                event_type="message_posted",
                payload={
                    "message_id": message_id,
                    "author_kind": author_kind.value,
                    "author_id": author_id,
                },
                created_at=now,
            )
            row = cursor.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
            assert row is not None
            return _row_to_message(row), True

    def create_subtask(
        self,
        *,
        subtask_id: str,
        parent_task_id: str,
        channel_id: str,
        owner_agent_id: str,
        hop_count: int,
        now: str,
    ) -> Task:
        """Queue a child subtask and transition its parent to `waiting_subtask`."""
        with immediate_transaction(self._conn) as cursor:
            parent_row = cursor.execute(
                "SELECT * FROM tasks WHERE id = ?",
                (parent_task_id,),
            ).fetchone()
            if parent_row is None:
                raise ValueError(f"Parent task '{parent_task_id}' not found.")

            cursor.execute(
                "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?",
                (TaskStatus.WAITING_SUBTASK.value, now, parent_task_id),
            )
            cursor.execute(
                """
                INSERT INTO tasks (
                    id, channel_id, parent_task_id, owner_agent_id, status,
                    turn_count, hop_count, attempts, last_error, isolation_path,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, 0, ?, 0, NULL, ?, ?, ?)
                """,
                (
                    subtask_id,
                    channel_id,
                    parent_task_id,
                    owner_agent_id,
                    TaskStatus.QUEUED.value,
                    hop_count,
                    parent_row["isolation_path"],
                    now,
                    now,
                ),
            )
            _insert_event(
                cursor,
                channel_id=channel_id,
                task_id=subtask_id,
                event_type="subtask_assigned",
                payload={
                    "parent_task_id": parent_task_id,
                    "owner_agent_id": owner_agent_id,
                    "hop_count": hop_count,
                },
                created_at=now,
            )
            row = cursor.execute("SELECT * FROM tasks WHERE id = ?", (subtask_id,)).fetchone()
            assert row is not None
            return _row_to_task(row)

    def update_task_state(
        self,
        task_id: str,
        *,
        status: TaskStatus,
        owner_agent_id: str | None = None,
        turn_count: int | None = None,
        hop_count: int | None = None,
        attempts: int | None = None,
        last_error: str | None = None,
        clear_last_error: bool = False,
        event_type: str | None = None,
        event_payload: dict[str, object] | None = None,
        now: str,
    ) -> Task:
        """Update selected task fields and optionally append an event atomically."""
        with immediate_transaction(self._conn) as cursor:
            row = cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                raise ValueError(f"Task '{task_id}' not found.")

            new_owner = owner_agent_id if owner_agent_id is not None else str(row["owner_agent_id"])
            new_turns = turn_count if turn_count is not None else int(row["turn_count"])
            new_hops = hop_count if hop_count is not None else int(row["hop_count"])
            new_attempts = attempts if attempts is not None else int(row["attempts"])
            if clear_last_error:
                new_error: str | None = None
            elif last_error is not None:
                new_error = last_error
            else:
                raw_err = row["last_error"]
                new_error = str(raw_err) if raw_err is not None else None

            cursor.execute(
                """
                UPDATE tasks
                SET status = ?, owner_agent_id = ?, turn_count = ?, hop_count = ?,
                    attempts = ?, last_error = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    status.value,
                    new_owner,
                    new_turns,
                    new_hops,
                    new_attempts,
                    new_error,
                    now,
                    task_id,
                ),
            )
            if event_type is not None:
                _insert_event(
                    cursor,
                    channel_id=str(row["channel_id"]),
                    task_id=task_id,
                    event_type=event_type,
                    payload=event_payload
                    if event_payload is not None
                    else {"status": status.value},
                    created_at=now,
                )
            updated = cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            assert updated is not None
            return _row_to_task(updated)

    def create_approval(
        self,
        *,
        approval_id: str,
        task_id: str,
        agent_id: str,
        action_kind: ApprovalActionKind,
        summary: str,
        payload: dict[str, object],
        now: str,
    ) -> Approval:
        """Create a pending approval gate and move its task to `waiting_approval`."""
        payload_json = json.dumps(payload, separators=(",", ":"))
        with immediate_transaction(self._conn) as cursor:
            t_row = cursor.execute(
                "SELECT channel_id FROM tasks WHERE id = ?",
                (task_id,),
            ).fetchone()
            if t_row is None:
                raise ValueError(f"Task '{task_id}' not found.")

            cursor.execute(
                "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?",
                (TaskStatus.WAITING_APPROVAL.value, now, task_id),
            )
            cursor.execute(
                """
                INSERT INTO approvals (
                    id, task_id, agent_id, action_kind, summary,
                    payload_json, status, feedback, created_at, resolved_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, NULL)
                """,
                (
                    approval_id,
                    task_id,
                    agent_id,
                    action_kind.value,
                    summary,
                    payload_json,
                    ApprovalStatus.PENDING.value,
                    now,
                ),
            )
            _insert_event(
                cursor,
                channel_id=str(t_row["channel_id"]),
                task_id=task_id,
                event_type="approval_requested",
                payload={
                    "approval_id": approval_id,
                    "action_kind": action_kind.value,
                    "summary": summary,
                },
                created_at=now,
            )
            row = cursor.execute(
                "SELECT * FROM approvals WHERE id = ?",
                (approval_id,),
            ).fetchone()
            assert row is not None
            return _row_to_approval(row)

    def resolve_approval(
        self,
        approval_id: str,
        *,
        status: ApprovalStatus,
        feedback: str | None,
        next_task_status: TaskStatus,
        now: str,
    ) -> Approval:
        """Resolve a pending approval record and update its task status atomically."""
        if status is ApprovalStatus.PENDING:
            raise ValueError("Resolved approval status cannot be 'pending'.")

        with immediate_transaction(self._conn) as cursor:
            row = cursor.execute(
                "SELECT * FROM approvals WHERE id = ?",
                (approval_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"Approval '{approval_id}' not found.")
            if str(row["status"]) != ApprovalStatus.PENDING.value:
                raise ValueError(f"Approval '{approval_id}' is already resolved ({row['status']}).")

            task_id = str(row["task_id"])
            t_row = cursor.execute(
                "SELECT channel_id FROM tasks WHERE id = ?",
                (task_id,),
            ).fetchone()
            assert t_row is not None

            cursor.execute(
                """
                UPDATE approvals
                SET status = ?, feedback = ?, resolved_at = ?
                WHERE id = ?
                """,
                (status.value, feedback, now, approval_id),
            )
            cursor.execute(
                "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?",
                (next_task_status.value, now, task_id),
            )
            _insert_event(
                cursor,
                channel_id=str(t_row["channel_id"]),
                task_id=task_id,
                event_type="approval_resolved",
                payload={
                    "approval_id": approval_id,
                    "status": status.value,
                    "next_task_status": next_task_status.value,
                },
                created_at=now,
            )
            updated = cursor.execute(
                "SELECT * FROM approvals WHERE id = ?",
                (approval_id,),
            ).fetchone()
            assert updated is not None
            return _row_to_approval(updated)

    def cancel_task_tree(self, root_task_id: str, *, now: str) -> list[str]:
        """Cancel a task and all non-terminal descendants plus pending approvals."""
        with immediate_transaction(self._conn) as cursor:
            root_row = cursor.execute(
                "SELECT id, channel_id FROM tasks WHERE id = ?",
                (root_task_id,),
            ).fetchone()
            if root_row is None:
                raise ValueError(f"Task '{root_task_id}' not found.")

            tree_rows = cursor.execute(
                """
                WITH RECURSIVE task_tree(id) AS (
                    SELECT id FROM tasks WHERE id = ?
                    UNION ALL
                    SELECT t.id FROM tasks t
                    INNER JOIN task_tree tt ON t.parent_task_id = tt.id
                )
                SELECT t.id, t.channel_id, t.status
                FROM tasks t
                INNER JOIN task_tree tt ON t.id = tt.id
                """,
                (root_task_id,),
            ).fetchall()

            cancelled_ids: list[str] = []
            for t_row in tree_rows:
                t_id = str(t_row["id"])
                if str(t_row["status"]) in _TERMINAL_TASK_STATUSES:
                    continue
                cursor.execute(
                    "UPDATE tasks SET status = ?, updated_at = ? WHERE id = ?",
                    (TaskStatus.CANCELLED.value, now, t_id),
                )
                cursor.execute(
                    """
                    UPDATE approvals
                    SET status = ?, resolved_at = ?
                    WHERE task_id = ? AND status = ?
                    """,
                    (
                        ApprovalStatus.CANCELLED.value,
                        now,
                        t_id,
                        ApprovalStatus.PENDING.value,
                    ),
                )
                _insert_event(
                    cursor,
                    channel_id=str(t_row["channel_id"]),
                    task_id=t_id,
                    event_type="task_cancelled",
                    payload={"root_task_id": root_task_id},
                    created_at=now,
                )
                cancelled_ids.append(t_id)

            return cancelled_ids

    def reconcile_interrupted_state(
        self,
        *,
        now: str,
    ) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
        """Atomically reconcile interrupted runs and orphaned approvals on startup.

        Returns `(paused_task_ids, pending_approval_ids, closed_orphan_approval_ids)`.
        """
        with immediate_transaction(self._conn) as cursor:
            running_rows = cursor.execute(
                """
                SELECT id, channel_id FROM tasks
                WHERE status = ?
                ORDER BY created_at ASC, rowid ASC
                """,
                (TaskStatus.RUNNING.value,),
            ).fetchall()

            paused_ids: list[str] = []
            for row in running_rows:
                t_id = str(row["id"])
                cursor.execute(
                    """
                    UPDATE tasks
                    SET status = ?, last_error = ?, updated_at = ?
                    WHERE id = ? AND status = ?
                    """,
                    (
                        TaskStatus.PAUSED.value,
                        "interrupted",
                        now,
                        t_id,
                        TaskStatus.RUNNING.value,
                    ),
                )
                if cursor.rowcount == 1:
                    _insert_event(
                        cursor,
                        channel_id=str(row["channel_id"]),
                        task_id=t_id,
                        event_type="task_interrupted",
                        payload={"reason": "interrupted"},
                        created_at=now,
                    )
                    paused_ids.append(t_id)

            placeholders = ",".join("?" for _ in _TERMINAL_TASK_STATUSES)
            orphan_rows = cursor.execute(
                f"""
                SELECT a.id, a.task_id, t.channel_id
                FROM approvals a
                INNER JOIN tasks t ON a.task_id = t.id
                WHERE a.status = ? AND t.status IN ({placeholders})
                ORDER BY a.created_at ASC, a.rowid ASC
                """,
                (ApprovalStatus.PENDING.value, *_TERMINAL_TASK_STATUSES),
            ).fetchall()

            closed_orphan_ids: list[str] = []
            for o_row in orphan_rows:
                apr_id = str(o_row["id"])
                cursor.execute(
                    """
                    UPDATE approvals
                    SET status = ?, resolved_at = ?
                    WHERE id = ? AND status = ?
                    """,
                    (
                        ApprovalStatus.CANCELLED.value,
                        now,
                        apr_id,
                        ApprovalStatus.PENDING.value,
                    ),
                )
                if cursor.rowcount == 1:
                    _insert_event(
                        cursor,
                        channel_id=str(o_row["channel_id"]),
                        task_id=str(o_row["task_id"]),
                        event_type="approval_orphan_closed",
                        payload={"approval_id": apr_id},
                        created_at=now,
                    )
                    closed_orphan_ids.append(apr_id)

            live_pending_rows = cursor.execute(
                """
                SELECT id FROM approvals
                WHERE status = ?
                ORDER BY created_at ASC, rowid ASC
                """,
                (ApprovalStatus.PENDING.value,),
            ).fetchall()
            pending_ids = tuple(str(r["id"]) for r in live_pending_rows)

            return tuple(paused_ids), pending_ids, tuple(closed_orphan_ids)

    def get_channel(self, channel_id: str) -> Channel | None:
        row = self._conn.execute(
            "SELECT * FROM channels WHERE id = ?",
            (channel_id,),
        ).fetchone()
        return _row_to_channel(row) if row is not None else None

    def list_channels(self) -> list[Channel]:
        rows = self._conn.execute(
            "SELECT * FROM channels ORDER BY created_at ASC, rowid ASC",
        ).fetchall()
        return [_row_to_channel(r) for r in rows]

    def find_root_task_id(self, task_id: str) -> str:
        """Walk `parent_task_id` pointers upward and return the root task ID."""
        current_id = task_id
        seen: set[str] = set()
        while True:
            if current_id in seen:
                raise RuntimeError(f"Cycle detected in task tree involving '{current_id}'.")
            seen.add(current_id)
            row = self._conn.execute(
                "SELECT parent_task_id FROM tasks WHERE id = ?",
                (current_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"Task '{current_id}' not found.")
            parent = row["parent_task_id"]
            if parent is None:
                return current_id
            current_id = str(parent)

    def get_task(self, task_id: str) -> Task | None:
        row = self._conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return _row_to_task(row) if row is not None else None

    def list_tasks(self, channel_id: str) -> list[Task]:
        rows = self._conn.execute(
            "SELECT * FROM tasks WHERE channel_id = ? ORDER BY created_at ASC, rowid ASC",
            (channel_id,),
        ).fetchall()
        return [_row_to_task(r) for r in rows]

    def list_messages(self, channel_id: str) -> list[Message]:
        rows = self._conn.execute(
            "SELECT * FROM messages WHERE channel_id = ? ORDER BY created_at ASC, rowid ASC",
            (channel_id,),
        ).fetchall()
        return [_row_to_message(r) for r in rows]

    def get_approval(self, approval_id: str) -> Approval | None:
        row = self._conn.execute(
            "SELECT * FROM approvals WHERE id = ?",
            (approval_id,),
        ).fetchone()
        return _row_to_approval(row) if row is not None else None

    def list_approvals_for_task(self, task_id: str) -> list[Approval]:
        rows = self._conn.execute(
            """
            SELECT * FROM approvals
            WHERE task_id = ?
            ORDER BY created_at ASC, rowid ASC
            """,
            (task_id,),
        ).fetchall()
        return [_row_to_approval(r) for r in rows]

    def list_pending_approvals(self, channel_id: str | None = None) -> list[Approval]:
        if channel_id is not None:
            rows = self._conn.execute(
                """
                SELECT a.* FROM approvals a
                INNER JOIN tasks t ON a.task_id = t.id
                WHERE a.status = ? AND t.channel_id = ?
                ORDER BY a.created_at ASC, a.rowid ASC
                """,
                (ApprovalStatus.PENDING.value, channel_id),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT * FROM approvals
                WHERE status = ?
                ORDER BY created_at ASC, rowid ASC
                """,
                (ApprovalStatus.PENDING.value,),
            ).fetchall()
        return [_row_to_approval(r) for r in rows]

    def append_event(
        self,
        *,
        channel_id: str,
        task_id: str | None,
        event_type: str,
        payload: dict[str, object],
        now: str,
    ) -> None:
        """Append a single durable audit event inside a `BEGIN IMMEDIATE` transaction."""
        with immediate_transaction(self._conn) as cursor:
            _insert_event(
                cursor,
                channel_id=channel_id,
                task_id=task_id,
                event_type=event_type,
                payload=payload,
                created_at=now,
            )

    def list_events(
        self,
        channel_id: str | None = None,
        *,
        after_seq: int = 0,
    ) -> list[EventRecord]:
        if channel_id is not None:
            rows = self._conn.execute(
                """
                SELECT * FROM events
                WHERE channel_id = ? AND seq > ?
                ORDER BY seq ASC
                """,
                (channel_id, after_seq),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM events WHERE seq > ? ORDER BY seq ASC",
                (after_seq,),
            ).fetchall()
        return [_row_to_event(r) for r in rows]
