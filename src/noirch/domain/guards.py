"""Turn and hop limit guards preventing runaway agent loops."""

from __future__ import annotations

from dataclasses import dataclass

from noirch.domain.models import WorkspaceLimits


@dataclass(frozen=True)
class LimitCheckResult:
    """Outcome of checking task execution counters against workspace limits."""

    exceeded: bool
    reason: str | None


def check_limits(
    *,
    turn_count: int,
    hop_count: int,
    limits: WorkspaceLimits,
) -> LimitCheckResult:
    """Return whether a task has reached its turn or hop ceiling."""
    if turn_count >= limits.max_turns_per_task:
        return LimitCheckResult(
            exceeded=True,
            reason=(f"Reached max_turns_per_task ({turn_count}/{limits.max_turns_per_task})."),
        )
    if hop_count >= limits.max_hops_per_request:
        return LimitCheckResult(
            exceeded=True,
            reason=(f"Reached max_hops_per_request ({hop_count}/{limits.max_hops_per_request})."),
        )
    return LimitCheckResult(exceeded=False, reason=None)
