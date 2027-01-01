"""Unit tests for RouterAPIAdapter using httpx.MockTransport."""

from __future__ import annotations

import asyncio
import json
from typing import cast

import httpx
import pytest

from noirch.adapters.base import AdapterErrorKind
from noirch.adapters.router_api import DEFAULT_RETRY_DELAYS, RouterAPIAdapter, RouterCatalogError
from noirch.config import REDACTED, HostConfig
from noirch.domain.models import ContextPacket

SECRET = "sk-noirch-test-secret-7777"


def _config(api_key: str | None = SECRET) -> HostConfig:
    return HostConfig(router_base_url="http://127.0.0.1:20128/v1", router_api_key=api_key)


def _packet() -> ContextPacket:
    return ContextPacket(
        channel_id="ch-1",
        task_id="task-1",
        agent_id="strategist",
        model="ag/gemini-4-argon-high",
        system_prompt="You plan cleanly.",
        user_prompt="Draft an outline.",
        char_count=34,
        omitted_messages=0,
    )


@pytest.mark.asyncio
async def test_run_turn_success_parses_content_usage_and_headers() -> None:
    seen_auth: list[str | None] = []
    seen_models: list[object] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        seen_auth.append(request.headers.get("Authorization"))
        body = json.loads(request.content.decode("utf-8"))
        assert body["stream"] is False
        seen_models.append(body["model"])
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": '{"reply":"ok","action":"final"}',
                        }
                    }
                ],
                "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
            },
        )

    adapter = RouterAPIAdapter(_config(), transport=httpx.MockTransport(handler))
    result = await adapter.run_turn(_packet(), asyncio.Event())

    assert result.ok
    assert result.raw_text == '{"reply":"ok","action":"final"}'
    assert result.usage is not None
    assert result.usage.prompt_tokens == 12
    assert result.usage.completion_tokens == 8
    assert result.usage.total_tokens == 20
    assert seen_auth == [f"Bearer {SECRET}"]
    assert seen_models == ["ag/gemini-4-argon-high"]


@pytest.mark.asyncio
async def test_list_and_validate_models_and_redacts_catalog_error() -> None:
    def ok_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/models"
        return httpx.Response(
            200,
            json={"data": [{"id": "ag/gemini-4-argon-high"}, {"id": "ag/claude-sonnet-5-5"}]},
        )

    adapter = RouterAPIAdapter(_config(), transport=httpx.MockTransport(ok_handler))
    missing = await adapter.validate_models({"ag/gemini-4-argon-high", "missing/model"})
    assert missing == ["missing/model"]

    def err_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text=f"Invalid key {SECRET}")

    err_adapter = RouterAPIAdapter(_config(), transport=httpx.MockTransport(err_handler))
    with pytest.raises(RouterCatalogError) as exc_info:
        await err_adapter.list_models()
    assert SECRET not in str(exc_info.value)
    assert REDACTED in str(exc_info.value)


@pytest.mark.asyncio
async def test_http_429_pauses_immediately_without_retry() -> None:
    calls = 0
    sleeps: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, text="quota exceeded")

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    adapter = RouterAPIAdapter(
        _config(),
        transport=httpx.MockTransport(handler),
        sleep_fn=fake_sleep,
    )
    result = await adapter.run_turn(_packet(), asyncio.Event())

    assert not result.ok and result.error is not None
    assert result.error.kind is AdapterErrorKind.USAGE_LIMIT
    assert result.error.status_code == 429
    assert result.error.retryable is False
    assert calls == 1
    assert sleeps == []


@pytest.mark.asyncio
async def test_http_503_retries_with_backoff_then_succeeds_or_fails() -> None:
    attempts = 0
    sleeps: list[float] = []

    def flaky_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(503, text="temporarily unavailable")
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"reply":"recovered","action":"final"}'}}]},
        )

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    adapter = RouterAPIAdapter(
        _config(),
        transport=httpx.MockTransport(flaky_handler),
        sleep_fn=fake_sleep,
    )
    ok_res = await adapter.run_turn(_packet(), asyncio.Event())
    assert ok_res.ok and attempts == 3
    assert tuple(sleeps) == DEFAULT_RETRY_DELAYS == (2.0, 8.0)

    # Now test exhaustion and secret redaction.
    fail_calls = 0
    fail_sleeps: list[float] = []

    def always_500(_request: httpx.Request) -> httpx.Response:
        nonlocal fail_calls
        fail_calls += 1
        return httpx.Response(500, text=f"Upstream echoed Bearer {SECRET}")

    async def record_sleep(delay: float) -> None:
        fail_sleeps.append(delay)

    fail_adapter = RouterAPIAdapter(
        _config(),
        transport=httpx.MockTransport(always_500),
        sleep_fn=record_sleep,
    )
    fail_res = await fail_adapter.run_turn(_packet(), asyncio.Event())
    assert not fail_res.ok and fail_res.error is not None
    assert fail_res.error.kind is AdapterErrorKind.PROVIDER_ERROR
    assert fail_calls == 3
    assert tuple(fail_sleeps) == (2.0, 8.0)
    assert SECRET not in fail_res.error.message
    assert REDACTED in fail_res.error.message


@pytest.mark.asyncio
async def test_timeout_retries_and_401_does_not_retry() -> None:
    timeout_calls = 0
    sleeps: list[float] = []

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        nonlocal timeout_calls
        timeout_calls += 1
        raise httpx.ReadTimeout("timed out", request=request)

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    t_adapter = RouterAPIAdapter(
        _config(),
        transport=httpx.MockTransport(timeout_handler),
        sleep_fn=fake_sleep,
    )
    t_res = await t_adapter.run_turn(_packet(), asyncio.Event())
    assert not t_res.ok and t_res.error is not None
    assert t_res.error.kind is AdapterErrorKind.TIMEOUT
    assert timeout_calls == 3
    assert tuple(sleeps) == (2.0, 8.0)

    auth_calls = 0
    auth_sleeps: list[float] = []

    def auth_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal auth_calls
        auth_calls += 1
        return httpx.Response(401, text=f"bad key {SECRET}")

    async def record_auth_sleep(delay: float) -> None:
        auth_sleeps.append(delay)

    a_adapter = RouterAPIAdapter(
        _config(),
        transport=httpx.MockTransport(auth_handler),
        sleep_fn=record_auth_sleep,
    )
    a_res = await a_adapter.run_turn(_packet(), asyncio.Event())
    assert not a_res.ok and a_res.error is not None
    assert a_res.error.kind is AdapterErrorKind.PROVIDER_ERROR
    assert a_res.error.status_code == 401
    assert a_res.error.retryable is False
    assert auth_calls == 1
    assert auth_sleeps == []
    assert SECRET not in a_res.error.message


@pytest.mark.asyncio
async def test_pre_cancelled_event_skips_http_call() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={})

    adapter = RouterAPIAdapter(_config(), transport=httpx.MockTransport(handler))
    cancel = asyncio.Event()
    cancel.set()
    res = await adapter.run_turn(_packet(), cancel)
    assert not res.ok and res.error is not None
    assert res.error.kind is AdapterErrorKind.CANCELLED
    assert calls == 0


@pytest.mark.asyncio
async def test_temperature_omitted_by_default_and_sent_when_configured() -> None:
    seen_bodies: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_bodies.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"reply":"ok","action":"final"}'}}]},
        )

    adapter = RouterAPIAdapter(_config(), transport=httpx.MockTransport(handler))
    await adapter.run_turn(_packet(), asyncio.Event())
    assert "temperature" not in seen_bodies[0]

    warm_packet = ContextPacket(
        channel_id="ch-1",
        task_id="task-1",
        agent_id="strategist",
        model="ag/gemini-4-argon-high",
        system_prompt="You write scripts.",
        user_prompt="Brainstorm hooks.",
        char_count=35,
        omitted_messages=0,
        temperature=0.7,
    )
    await adapter.run_turn(warm_packet, asyncio.Event())
    assert seen_bodies[1]["temperature"] == 0.7


class _ChunkedAsyncStream(httpx.AsyncByteStream):
    def __init__(self, chunks: list[bytes], *, on_chunk_yield: asyncio.Event | None = None) -> None:
        self._chunks = chunks
        self._on_chunk_yield = on_chunk_yield

    async def __aiter__(self):
        for idx, chunk in enumerate(self._chunks):
            yield chunk
            if idx == 0 and self._on_chunk_yield is not None:
                self._on_chunk_yield.set()
            await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_run_turn_streaming_emits_chunks_and_usage() -> None:
    seen_bodies: list[dict[str, object]] = []
    emitted: list[str] = []

    sse_lines = [
        b'data: {"choices":[{"delta":{"content":"Halo "}}]}\n\n',
        b": keepalive\n\n",
        b'data: {"choices":[{"delta":{"content":"dunia!"}}]}\n\n',
        (
            b'data: {"choices":[],"usage":{"prompt_tokens":10,'
            b'"completion_tokens":5,"total_tokens":15}}\n\n'
        ),
        b"data: [DONE]\n\n",
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_bodies.append(body)
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_ChunkedAsyncStream(sse_lines),
        )

    adapter = RouterAPIAdapter(_config(), transport=httpx.MockTransport(handler))
    assert adapter.capabilities().streaming is True
    result = await adapter.run_turn_streaming(
        _packet(),
        asyncio.Event(),
        on_chunk=emitted.append,
    )

    assert result.ok
    assert result.raw_text == "Halo dunia!"
    assert emitted == ["Halo ", "dunia!"]
    assert result.usage is not None
    assert result.usage.total_tokens == 15
    assert seen_bodies[0]["stream"] is True
    assert seen_bodies[0]["stream_options"] == {"include_usage": True}


@pytest.mark.asyncio
async def test_run_turn_streaming_retries_without_stream_options_on_400() -> None:
    seen_bodies: list[dict[str, object]] = []
    emitted: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_bodies.append(body)
        if "stream_options" in body:
            return httpx.Response(400, text="stream_options unsupported")
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_ChunkedAsyncStream(
                [b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n\n']
            ),
        )

    adapter = RouterAPIAdapter(_config(), transport=httpx.MockTransport(handler))
    result = await adapter.run_turn_streaming(
        _packet(),
        asyncio.Event(),
        on_chunk=emitted.append,
    )

    assert result.ok
    assert result.raw_text == "ok"
    assert emitted == ["ok"]
    assert len(seen_bodies) == 2
    assert "stream_options" in seen_bodies[0]
    assert "stream_options" not in seen_bodies[1]


@pytest.mark.asyncio
async def test_run_turn_streaming_falls_back_to_non_streaming_on_400() -> None:
    seen_streams: list[object] = []
    emitted: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_streams.append(body["stream"])
        if body["stream"] is True:
            return httpx.Response(400, text="streaming disabled")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "fallback reply"}}],
                "usage": {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6},
            },
        )

    adapter = RouterAPIAdapter(_config(), transport=httpx.MockTransport(handler))
    result = await adapter.run_turn_streaming(
        _packet(),
        asyncio.Event(),
        on_chunk=emitted.append,
    )

    assert result.ok
    assert result.raw_text == "fallback reply"
    assert emitted == ["fallback reply"]
    assert seen_streams == [True, True, False]


@pytest.mark.asyncio
async def test_run_turn_streaming_cancels_immediately_mid_stream() -> None:
    cancel = asyncio.Event()
    emitted: list[str] = []

    class _SlowCancellingStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"choices":[{"delta":{"content":"First "}}]}\n\n'
            await asyncio.sleep(5.0)
            yield b'data: {"choices":[{"delta":{"content":"Never"}}]}\n\n'

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_SlowCancellingStream(),
        )

    def on_chunk(delta: str) -> None:
        emitted.append(delta)
        cancel.set()

    adapter = RouterAPIAdapter(_config(), transport=httpx.MockTransport(handler))
    result = await adapter.run_turn_streaming(_packet(), cancel, on_chunk=on_chunk)

    assert not result.ok and result.error is not None
    assert result.error.kind is AdapterErrorKind.CANCELLED
    assert emitted == ["First "]


@pytest.mark.asyncio
async def test_run_turn_streaming_429_pauses_without_retry() -> None:
    calls = 0
    sleeps: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, text="quota exceeded")

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    adapter = RouterAPIAdapter(
        _config(),
        transport=httpx.MockTransport(handler),
        sleep_fn=fake_sleep,
    )
    result = await adapter.run_turn_streaming(
        _packet(),
        asyncio.Event(),
        on_chunk=lambda _chunk: None,
    )

    assert not result.ok and result.error is not None
    assert result.error.kind is AdapterErrorKind.USAGE_LIMIT
    assert result.error.status_code == 429
    assert result.error.retryable is False
    assert calls == 1
    assert sleeps == []


@pytest.mark.asyncio
async def test_run_turn_sends_multimodal_images_and_falls_back_on_400() -> None:
    from noirch.domain.models import ImageAttachment

    img_packet = ContextPacket(
        channel_id="ch-1",
        task_id="task-1",
        agent_id="strategist",
        model="ag/claude-sonnet-5-5",
        system_prompt="Inspect UI.",
        user_prompt="Check text overlap.",
        char_count=30,
        omitted_messages=0,
        images=(
            ImageAttachment(
                path="out/frame-01.png",
                media_type="image/png",
                data_url="data:image/png;base64,iVBORw0KGgo=",
                width=1080,
                height=1920,
            ),
        ),
    )

    seen_bodies: list[dict[str, object]] = []

    def ok_handler(request: httpx.Request) -> httpx.Response:
        seen_bodies.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Looks clean."}}]},
        )

    adapter = RouterAPIAdapter(_config(), transport=httpx.MockTransport(ok_handler))
    res = await adapter.run_turn(img_packet, asyncio.Event())
    assert res.ok
    msgs = cast(list[dict[str, object]], seen_bodies[0]["messages"])
    user_content = cast(list[dict[str, object]], msgs[1]["content"])
    assert user_content[0]["type"] == "text"
    assert user_content[1] == {
        "type": "image_url",
        "image_url": {"url": "data:image/png;base64,iVBORw0KGgo=", "detail": "high"},
    }

    # Now verify HTTP 400 fallback for non-vision routes.
    fb_bodies: list[dict[str, object]] = []

    def fallback_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        fb_bodies.append(body)
        if len(fb_bodies) == 1:
            return httpx.Response(400, text="image_url not supported by model")
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Text fallback reply."}}]},
        )

    fb_adapter = RouterAPIAdapter(_config(), transport=httpx.MockTransport(fallback_handler))
    fb_res = await fb_adapter.run_turn(img_packet, asyncio.Event())
    assert fb_res.ok and fb_res.raw_text == "Text fallback reply."
    assert len(fb_bodies) == 2
    fb_msgs = cast(list[dict[str, object]], fb_bodies[1]["messages"])
    fb_user_content = fb_msgs[1]["content"]
    assert isinstance(fb_user_content, str)
    assert "rejected image attachments" in fb_user_content


@pytest.mark.asyncio
async def test_run_turn_streaming_sends_images_and_falls_back_on_400() -> None:
    from noirch.domain.models import ImageAttachment

    img_packet = ContextPacket(
        channel_id="ch-1",
        task_id="task-1",
        agent_id="strategist",
        model="ag/gemini-4-neon-high",
        system_prompt="Inspect UI.",
        user_prompt="Check alignment.",
        char_count=30,
        omitted_messages=0,
        images=(
            ImageAttachment(
                path="out/frame-02.png",
                media_type="image/png",
                data_url="data:image/png;base64,iVBORw0KGgo=",
                width=1080,
                height=1920,
            ),
        ),
    )

    calls: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        calls.append(body)
        if len(calls) <= 2:
            return httpx.Response(400, text="multimodal not supported")
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_ChunkedAsyncStream(
                [b'data: {"choices":[{"delta":{"content":"Fallback stream"}}]}\n\ndata: [DONE]\n\n']
            ),
        )

    emitted: list[str] = []
    adapter = RouterAPIAdapter(_config(), transport=httpx.MockTransport(handler))
    res = await adapter.run_turn_streaming(img_packet, asyncio.Event(), on_chunk=emitted.append)
    assert res.ok and res.raw_text == "Fallback stream"
    assert emitted == ["Fallback stream"]
    call0_msgs = cast(list[dict[str, object]], calls[0]["messages"])
    call2_msgs = cast(list[dict[str, object]], calls[2]["messages"])
    assert isinstance(call0_msgs[1]["content"], list)
    assert isinstance(call2_msgs[1]["content"], str)
