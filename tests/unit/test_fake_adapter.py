"""Unit tests for the WorkerAdapter contract and FakeWorkerAdapter."""

from __future__ import annotations

import asyncio

import pytest

from noirch.adapters.base import (
    AdapterErrorKind,
    TurnError,
    TurnResult,
    WorkerAdapter,
)
from noirch.adapters.fake import FakeWorkerAdapter
from noirch.domain.models import ContextPacket


def _packet(agent_id: str, turn_label: str = "hello") -> ContextPacket:
    return ContextPacket(
        channel_id="ch-1",
        task_id="task-1",
        agent_id=agent_id,
        model="mock-model",
        system_prompt="sys",
        user_prompt=turn_label,
        char_count=3 + len(turn_label),
        omitted_messages=0,
    )


@pytest.mark.asyncio
async def test_fake_adapter_conforms_and_serves_global_and_per_agent_queues() -> None:
    adapter: WorkerAdapter = FakeWorkerAdapter(
        responses=['{"reply":"global","action":"final"}'],
        by_agent={
            "critic": [
                '{"reply":"critique","action":"reply"}',
                lambda pkt: f'{{"reply":"echo {pkt.user_prompt}","action":"reply"}}',
            ]
        },
        available_models={"m1", "m2"},
    )
    caps = adapter.capabilities()
    assert caps.streaming is False
    assert caps.supports_cancel is True
    assert await adapter.list_models() == {"m1", "m2"}

    cancel = asyncio.Event()
    res1 = await adapter.run_turn(_packet("critic", "first"), cancel)
    res2 = await adapter.run_turn(_packet("critic", "second"), cancel)
    res3 = await adapter.run_turn(_packet("strategist", "third"), cancel)
    res4 = await adapter.run_turn(_packet("strategist", "fourth"), cancel)

    assert res1.ok and res1.raw_text == '{"reply":"critique","action":"reply"}'
    assert res2.ok and res2.raw_text == '{"reply":"echo second","action":"reply"}'
    assert res3.ok and res3.raw_text == '{"reply":"global","action":"final"}'
    assert not res4.ok and res4.error is not None
    assert res4.error.kind is AdapterErrorKind.PROVIDER_ERROR


@pytest.mark.asyncio
async def test_fake_adapter_respects_cancel_and_records_packets() -> None:
    fake = FakeWorkerAdapter(
        responses=[TurnResult.failure(TurnError(kind=AdapterErrorKind.USAGE_LIMIT, message="429"))]
    )
    assert await fake.list_models() is None

    cancelled = asyncio.Event()
    cancelled.set()
    pkt = _packet("strategist", "stop-me")
    res = await fake.run_turn(pkt, cancelled)
    assert not res.ok and res.error is not None
    assert res.error.kind is AdapterErrorKind.CANCELLED
    assert fake.recorded_packets == [pkt]
