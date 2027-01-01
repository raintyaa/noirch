"""Deterministic offline WorkerAdapter double for automated testing."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable, Mapping, Sequence

from noirch.adapters.base import (
    AdapterCapabilities,
    AdapterErrorKind,
    StreamChunkCallback,
    TurnError,
    TurnResult,
)
from noirch.domain.models import ContextPacket

type ScriptedStep = TurnResult | str | Callable[[ContextPacket], TurnResult | str]


class FakeWorkerAdapter:
    """Scriptable offline worker adapter that records every incoming ContextPacket."""

    def __init__(
        self,
        *,
        responses: Sequence[ScriptedStep] | None = None,
        by_agent: Mapping[str, Sequence[ScriptedStep]] | None = None,
        available_models: set[str] | None = None,
        streaming: bool = False,
        chunk_size: int = 24,
    ) -> None:
        self._responses: deque[ScriptedStep] = (
            deque(responses) if responses is not None else deque()
        )
        self._by_agent: dict[str, deque[ScriptedStep]] = {
            agent_id: deque(steps) for agent_id, steps in (by_agent or {}).items()
        }
        self._available_models: set[str] | None = (
            set(available_models) if available_models is not None else None
        )
        self._streaming = streaming
        self._chunk_size = max(1, chunk_size)
        self.recorded_packets: list[ContextPacket] = []

    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(streaming=self._streaming, supports_cancel=True)

    async def list_models(self) -> set[str] | None:
        if self._available_models is None:
            return None
        return set(self._available_models)

    async def run_turn(
        self,
        packet: ContextPacket,
        cancel_event: asyncio.Event,
    ) -> TurnResult:
        self.recorded_packets.append(packet)
        if cancel_event.is_set():
            return TurnResult.failure(
                TurnError(kind=AdapterErrorKind.CANCELLED, message="Turn cancelled.")
            )

        queue = self._by_agent.get(packet.agent_id)
        if queue is not None and len(queue) > 0:
            step = queue.popleft()
        elif self._responses:
            step = self._responses.popleft()
        else:
            return TurnResult.failure(
                TurnError(
                    kind=AdapterErrorKind.PROVIDER_ERROR,
                    message=f"No scripted response remaining for agent '{packet.agent_id}'.",
                )
            )

        value = step(packet) if callable(step) else step
        if isinstance(value, TurnResult):
            return value
        return TurnResult.success(value)

    async def run_turn_streaming(
        self,
        packet: ContextPacket,
        cancel_event: asyncio.Event,
        *,
        on_chunk: StreamChunkCallback,
    ) -> TurnResult:
        result = await self.run_turn(packet, cancel_event)
        if not result.ok or result.raw_text is None:
            return result
        text = result.raw_text
        for start in range(0, len(text), self._chunk_size):
            if cancel_event.is_set():
                return TurnResult.failure(
                    TurnError(kind=AdapterErrorKind.CANCELLED, message="Turn cancelled.")
                )
            on_chunk(text[start : start + self._chunk_size])
            await asyncio.sleep(0)
        return result
