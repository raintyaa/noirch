"""Startup crash recovery reconciliation for interrupted Noirch runs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from noirch.store.repository import StateRepository


@dataclass(frozen=True)
class RecoveryReport:
    """Summary of state reconciled when starting or resuming a Noirch run."""

    paused_task_ids: tuple[str, ...]
    pending_approval_ids: tuple[str, ...]
    closed_orphan_approval_ids: tuple[str, ...]


def reconcile_on_startup(
    repo: StateRepository,
    *,
    now: str | None = None,
) -> RecoveryReport:
    """Reconcile orphaned `running` tasks and terminal-task pending approvals.

    - Tasks left in `running` become `paused` with `last_error = "interrupted"`.
      They are never re-queued automatically.
    - Pending approvals on terminal tasks (`completed`, `cancelled`, `failed`)
      are closed as `cancelled` (terminal settlement).
    - Pending approvals on live tasks remain `pending` so the CLI can re-prompt.
    """
    timestamp = now if now is not None else datetime.now(UTC).isoformat()
    paused_ids, pending_ids, closed_orphan_ids = repo.reconcile_interrupted_state(
        now=timestamp,
    )
    return RecoveryReport(
        paused_task_ids=paused_ids,
        pending_approval_ids=pending_ids,
        closed_orphan_approval_ids=closed_orphan_ids,
    )
