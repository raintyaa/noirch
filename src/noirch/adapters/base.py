"""Capability-based WorkerAdapter protocol and normalized turn result types."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable

from noirch.domain.models import ContextPacket

type StreamChunkCallback = Callable[[str], None]


class AdapterErrorKind(StrEnum):
    """Normalized failure classes consumed by the orchestration retry policy."""

    TIMEOUT = "timeout"
    PROVIDER_ERROR = "provider_error"
    USAGE_LIMIT = "usage_limit"
    INVALID_OUTPUT = "invalid_output"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class AdapterCapabilities:
    """Declared capabilities inspected by core orchestration instead of vendor names."""

    streaming: bool = False
    supports_cancel: bool = True


@dataclass(frozen=True)
class TokenUsage:
    """Optional token accounting returned by a model provider."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


@dataclass(frozen=True)
class TurnError:
    """Classified error returned when a worker turn fails."""

    kind: AdapterErrorKind
    message: str
    status_code: int | None = None
    retryable: bool = False


@dataclass(frozen=True)
class TurnResult:
    """Normalized outcome of executing one worker turn."""

    raw_text: str | None = None
    usage: TokenUsage | None = None
    error: TurnError | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and self.raw_text is not None

    @classmethod
    def success(cls, raw_text: str, *, usage: TokenUsage | None = None) -> TurnResult:
        return cls(raw_text=raw_text, usage=usage, error=None)

    @classmethod
    def failure(cls, error: TurnError) -> TurnResult:
        return cls(raw_text=None, usage=None, error=error)


class WorkerAdapter(Protocol):
    """Vendor-agnostic contract implemented by all Noirch worker adapters."""

    def capabilities(self) -> AdapterCapabilities: ...

    async def list_models(self) -> set[str] | None: ...

    async def run_turn(self, packet: ContextPacket, cancel_event: asyncio.Event) -> TurnResult: ...


@runtime_checkable
class StreamingWorkerAdapter(WorkerAdapter, Protocol):
    """Optional capability protocol for adapters that emit incremental text chunks."""

    async def run_turn_streaming(
        self,
        packet: ContextPacket,
        cancel_event: asyncio.Event,
        *,
        on_chunk: StreamChunkCallback,
    ) -> TurnResult: ...
