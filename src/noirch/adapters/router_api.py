"""OpenAI-compatible router adapter (9Router) with retries, 429 pause, and redaction."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import cast

import httpx

from noirch.adapters.base import (
    AdapterCapabilities,
    AdapterErrorKind,
    StreamChunkCallback,
    TokenUsage,
    TurnError,
    TurnResult,
)
from noirch.config import HostConfig, redact_secrets
from noirch.domain.models import ContextPacket

DEFAULT_RETRY_DELAYS: tuple[float, ...] = (2.0, 8.0)
_MAX_ERROR_CHARS = 500


class RouterCatalogError(RuntimeError):
    """Raised when querying or parsing the router `/models` catalog fails."""


def _safe_error_text(raw: str, config: HostConfig) -> str:
    redacted = redact_secrets(raw.strip(), config.secrets())
    if len(redacted) > _MAX_ERROR_CHARS:
        return f"{redacted[: _MAX_ERROR_CHARS - 3]}..."
    return redacted


async def _await_or_cancel[T](
    coro: Awaitable[T],
    cancel_event: asyncio.Event,
) -> tuple[bool, T | None]:
    """Await `coro` unless `cancel_event` fires first.

    Returns `(cancelled, value)`.
    """

    async def _run_work() -> T:
        return await coro

    work_task = asyncio.create_task(_run_work())
    cancel_task = asyncio.create_task(cancel_event.wait())
    done, pending = await asyncio.wait(
        {work_task, cancel_task},
        return_when=asyncio.FIRST_COMPLETED,
    )
    for task in pending:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    if cancel_task in done and work_task not in done:
        return True, None
    return False, work_task.result()


def _parse_usage(payload: dict[str, object]) -> TokenUsage | None:
    raw_usage = payload.get("usage")
    if not isinstance(raw_usage, dict):
        return None
    usage = cast(dict[str, object], raw_usage)
    prompt = usage.get("prompt_tokens")
    completion = usage.get("completion_tokens")
    total = usage.get("total_tokens")
    return TokenUsage(
        prompt_tokens=prompt if isinstance(prompt, int) and not isinstance(prompt, bool) else 0,
        completion_tokens=(
            completion if isinstance(completion, int) and not isinstance(completion, bool) else 0
        ),
        total_tokens=total if isinstance(total, int) and not isinstance(total, bool) else 0,
    )


def _parse_choice_content(payload: object) -> tuple[str | None, TokenUsage | None]:
    if not isinstance(payload, dict):
        return None, None
    body = cast(dict[str, object], payload)
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        return None, None
    first = cast(object, choices[0])
    if not isinstance(first, dict):
        return None, None
    first_dict = cast(dict[str, object], first)
    message = first_dict.get("message")
    if not isinstance(message, dict):
        return None, None
    content = cast(dict[str, object], message).get("content")
    if not isinstance(content, str) or not content.strip():
        return None, None
    return content, _parse_usage(body)


def _parse_stream_delta(payload: object) -> tuple[str | None, TokenUsage | None]:
    if not isinstance(payload, dict):
        return None, None
    body = cast(dict[str, object], payload)
    usage = _parse_usage(body)
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        return None, usage
    first = cast(object, choices[0])
    if not isinstance(first, dict):
        return None, usage
    first_dict = cast(dict[str, object], first)
    delta_obj = first_dict.get("delta")
    if isinstance(delta_obj, dict):
        content = cast(dict[str, object], delta_obj).get("content")
        if isinstance(content, str) and content:
            return content, usage
    message = first_dict.get("message")
    if isinstance(message, dict):
        content = cast(dict[str, object], message).get("content")
        if isinstance(content, str) and content:
            return content, usage
    return None, usage


def _build_chat_messages(
    packet: ContextPacket,
    *,
    include_images: bool,
    vision_fallback_note: bool = False,
) -> list[dict[str, object]]:
    if include_images and packet.images:
        parts: list[dict[str, object]] = [{"type": "text", "text": packet.user_prompt}]
        for img in packet.images:
            parts.append(
                {
                    "type": "image_url",
                    "image_url": {"url": img.data_url, "detail": "high"},
                }
            )
        return [
            {"role": "system", "content": packet.system_prompt},
            {"role": "user", "content": parts},
        ]

    user_text = packet.user_prompt
    if vision_fallback_note and packet.images:
        paths = ", ".join(img.path for img in packet.images)
        user_text = (
            f"{packet.user_prompt}\n\n"
            f"[System] This model route rejected image attachments ({paths}). "
            "Continue using text context only and mention that you could not view the pixels."
        )
    return [
        {"role": "system", "content": packet.system_prompt},
        {"role": "user", "content": user_text},
    ]


def _parse_model_ids(payload: object) -> set[str]:
    if not isinstance(payload, dict):
        raise RouterCatalogError("Invalid /models response: expected a JSON object.")
    raw_data = cast(dict[str, object], payload).get("data")
    if not isinstance(raw_data, list):
        raise RouterCatalogError("Invalid /models response: missing 'data' array.")
    model_ids: set[str] = set()
    for item in cast(list[object], raw_data):
        if isinstance(item, dict):
            model_id = cast(dict[str, object], item).get("id")
            if isinstance(model_id, str) and model_id.strip():
                model_ids.add(model_id.strip())
    return model_ids


class RouterAPIAdapter:
    """Async OpenAI-compatible client pointing to host-configured router endpoint."""

    def __init__(
        self,
        config: HostConfig,
        *,
        timeout_seconds: float = 120.0,
        retry_delays: tuple[float, ...] = DEFAULT_RETRY_DELAYS,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._config = config
        self._timeout_seconds = timeout_seconds
        self._retry_delays = retry_delays
        self._transport = transport
        self._sleep_fn = sleep_fn

    def capabilities(self) -> AdapterCapabilities:
        return AdapterCapabilities(streaming=True, supports_cancel=True)

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._config.router_api_key:
            headers["Authorization"] = f"Bearer {self._config.router_api_key}"
        return headers

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=self._timeout_seconds,
            transport=self._transport,
        )

    async def list_models(self) -> set[str]:
        """Fetch available model IDs from `GET {router_base_url}/models`."""
        url = f"{self._config.router_base_url}/models"
        try:
            async with self._client() as client:
                response = await client.get(url, headers=self._headers())
        except httpx.HTTPError as exc:
            raise RouterCatalogError(
                f"Failed to query router /models: {_safe_error_text(str(exc), self._config)}"
            ) from exc

        if response.status_code != 200:
            detail = _safe_error_text(response.text, self._config)
            raise RouterCatalogError(
                f"Router /models returned HTTP {response.status_code}: {detail}"
            )

        try:
            payload: object = response.json()
        except ValueError as exc:
            raise RouterCatalogError(
                f"Router /models returned invalid JSON: {_safe_error_text(str(exc), self._config)}"
            ) from exc

        return _parse_model_ids(payload)

    async def validate_models(self, required_models: set[str]) -> list[str]:
        """Return sorted model IDs from `required_models` missing from the router catalog."""
        available = await self.list_models()
        return sorted(required_models - available)

    async def run_turn(
        self,
        packet: ContextPacket,
        cancel_event: asyncio.Event,
    ) -> TurnResult:
        """Execute one chat completion turn with bounded retries and 429 pause policy."""
        url = f"{self._config.router_base_url}/chat/completions"
        using_images = bool(packet.images)
        request_body: dict[str, object] = {
            "model": packet.model,
            "stream": False,
            "messages": _build_chat_messages(packet, include_images=using_images),
        }
        if packet.temperature is not None:
            request_body["temperature"] = packet.temperature
        max_attempts = 1 + len(self._retry_delays)
        last_error = TurnError(
            kind=AdapterErrorKind.PROVIDER_ERROR,
            message="Router turn failed before receiving a response.",
        )

        async with self._client() as client:
            attempt = 0
            while attempt < max_attempts:
                if cancel_event.is_set():
                    return TurnResult.failure(
                        TurnError(kind=AdapterErrorKind.CANCELLED, message="Turn cancelled.")
                    )

                try:
                    cancelled, response = await _await_or_cancel(
                        client.post(url, headers=self._headers(), json=request_body),
                        cancel_event,
                    )
                except httpx.TimeoutException as exc:
                    last_error = TurnError(
                        kind=AdapterErrorKind.TIMEOUT,
                        message=(
                            f"Router request timed out: {_safe_error_text(str(exc), self._config)}"
                        ),
                        retryable=True,
                    )
                except httpx.HTTPError as exc:
                    last_error = TurnError(
                        kind=AdapterErrorKind.PROVIDER_ERROR,
                        message=(f"Router HTTP error: {_safe_error_text(str(exc), self._config)}"),
                        retryable=True,
                    )
                else:
                    if cancelled or response is None:
                        return TurnResult.failure(
                            TurnError(kind=AdapterErrorKind.CANCELLED, message="Turn cancelled.")
                        )

                    if response.status_code == 200:
                        try:
                            payload: object = response.json()
                        except ValueError as exc:
                            return TurnResult.failure(
                                TurnError(
                                    kind=AdapterErrorKind.INVALID_OUTPUT,
                                    message=(
                                        "Router returned invalid JSON: "
                                        f"{_safe_error_text(str(exc), self._config)}"
                                    ),
                                    status_code=200,
                                    retryable=False,
                                )
                            )
                        content, usage = _parse_choice_content(payload)
                        if content is None:
                            return TurnResult.failure(
                                TurnError(
                                    kind=AdapterErrorKind.INVALID_OUTPUT,
                                    message=(
                                        "Router response missing non-empty "
                                        "choices[0].message.content."
                                    ),
                                    status_code=200,
                                    retryable=False,
                                )
                            )
                        return TurnResult.success(content, usage=usage)

                    detail = _safe_error_text(response.text, self._config)
                    if using_images and response.status_code in (400, 422):
                        using_images = False
                        request_body = {
                            **request_body,
                            "messages": _build_chat_messages(
                                packet,
                                include_images=False,
                                vision_fallback_note=True,
                            ),
                        }
                        continue

                    if response.status_code == 429:
                        return TurnResult.failure(
                            TurnError(
                                kind=AdapterErrorKind.USAGE_LIMIT,
                                message=f"Router usage limit (HTTP 429): {detail}",
                                status_code=429,
                                retryable=False,
                            )
                        )

                    if response.status_code >= 500:
                        last_error = TurnError(
                            kind=AdapterErrorKind.PROVIDER_ERROR,
                            message=f"Router server error (HTTP {response.status_code}): {detail}",
                            status_code=response.status_code,
                            retryable=True,
                        )
                    else:
                        return TurnResult.failure(
                            TurnError(
                                kind=AdapterErrorKind.PROVIDER_ERROR,
                                message=(
                                    f"Router client error (HTTP {response.status_code}): {detail}"
                                ),
                                status_code=response.status_code,
                                retryable=False,
                            )
                        )

                if attempt < len(self._retry_delays):
                    delay = self._retry_delays[attempt]
                    cancelled, _ = await _await_or_cancel(self._sleep_fn(delay), cancel_event)
                    if cancelled:
                        return TurnResult.failure(
                            TurnError(kind=AdapterErrorKind.CANCELLED, message="Turn cancelled.")
                        )
                attempt += 1

        return TurnResult.failure(last_error)

    async def run_turn_streaming(
        self,
        packet: ContextPacket,
        cancel_event: asyncio.Event,
        *,
        on_chunk: StreamChunkCallback,
    ) -> TurnResult:
        """Execute one chat completion turn using OpenAI-compatible SSE streaming.

        Falls back cleanly when an upstream route rejects `stream_options` or returns
        a non-SSE JSON body / HTTP 400 before any text chunk has been emitted.
        """
        url = f"{self._config.router_base_url}/chat/completions"
        using_images = bool(packet.images)
        request_body: dict[str, object] = {
            "model": packet.model,
            "stream": True,
            "stream_options": {"include_usage": True},
            "messages": _build_chat_messages(packet, include_images=using_images),
        }
        if packet.temperature is not None:
            request_body["temperature"] = packet.temperature

        max_attempts = 1 + len(self._retry_delays)
        last_error = TurnError(
            kind=AdapterErrorKind.PROVIDER_ERROR,
            message="Router streaming turn failed before receiving a response.",
        )

        async def _execute_stream_once(
            client: httpx.AsyncClient,
            body: dict[str, object],
        ) -> tuple[int, str, TurnResult | None, int]:
            chunks: list[str] = []
            usage: TokenUsage | None = None
            async with client.stream("POST", url, headers=self._headers(), json=body) as response:
                status = response.status_code
                if status != 200:
                    raw_err = (await response.aread()).decode("utf-8", errors="replace")
                    return status, raw_err, None, 0

                content_type = response.headers.get("content-type", "").lower()
                if "application/json" in content_type and "text/event-stream" not in content_type:
                    raw_json = await response.aread()
                    try:
                        payload: object = json.loads(raw_json.decode("utf-8", errors="replace"))
                    except ValueError as exc:
                        return (
                            200,
                            "",
                            TurnResult.failure(
                                TurnError(
                                    kind=AdapterErrorKind.INVALID_OUTPUT,
                                    message=(
                                        "Router returned invalid JSON: "
                                        f"{_safe_error_text(str(exc), self._config)}"
                                    ),
                                    status_code=200,
                                    retryable=False,
                                )
                            ),
                            0,
                        )
                    content, parsed_usage = _parse_choice_content(payload)
                    if content is None:
                        return (
                            200,
                            "",
                            TurnResult.failure(
                                TurnError(
                                    kind=AdapterErrorKind.INVALID_OUTPUT,
                                    message=(
                                        "Router response missing non-empty "
                                        "choices[0].message.content."
                                    ),
                                    status_code=200,
                                    retryable=False,
                                )
                            ),
                            0,
                        )
                    on_chunk(content)
                    return 200, "", TurnResult.success(content, usage=parsed_usage), 1

                async for raw_line in response.aiter_lines():
                    line = raw_line.strip()
                    if not line or line.startswith(":"):
                        continue
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        obj: object = json.loads(data)
                    except ValueError:
                        continue
                    delta, chunk_usage = _parse_stream_delta(obj)
                    if chunk_usage is not None:
                        usage = chunk_usage
                    if delta:
                        chunks.append(delta)
                        on_chunk(delta)

                full_text = "".join(chunks)
                if not full_text.strip():
                    return (
                        200,
                        "",
                        TurnResult.failure(
                            TurnError(
                                kind=AdapterErrorKind.INVALID_OUTPUT,
                                message=("Router stream ended without non-empty delta content."),
                                status_code=200,
                                retryable=False,
                            )
                        ),
                        len(chunks),
                    )
                return 200, "", TurnResult.success(full_text, usage=usage), len(chunks)

        dropped_stream_options = False
        attempt = 0
        async with self._client() as client:
            while attempt < max_attempts:
                if cancel_event.is_set():
                    return TurnResult.failure(
                        TurnError(kind=AdapterErrorKind.CANCELLED, message="Turn cancelled.")
                    )

                emitted_chunks = 0
                try:
                    cancelled, outcome = await _await_or_cancel(
                        _execute_stream_once(client, request_body),
                        cancel_event,
                    )
                except httpx.TimeoutException as exc:
                    last_error = TurnError(
                        kind=AdapterErrorKind.TIMEOUT,
                        message=(
                            f"Router request timed out: {_safe_error_text(str(exc), self._config)}"
                        ),
                        retryable=True,
                    )
                except httpx.HTTPError as exc:
                    last_error = TurnError(
                        kind=AdapterErrorKind.PROVIDER_ERROR,
                        message=(f"Router HTTP error: {_safe_error_text(str(exc), self._config)}"),
                        retryable=True,
                    )
                else:
                    if cancelled or outcome is None:
                        return TurnResult.failure(
                            TurnError(kind=AdapterErrorKind.CANCELLED, message="Turn cancelled.")
                        )
                    status_code, raw_err, turn_result, emitted_chunks = outcome
                    if status_code == 200 and turn_result is not None:
                        return turn_result

                    detail = _safe_error_text(raw_err, self._config)
                    if status_code in (400, 422) and emitted_chunks == 0:
                        if (
                            status_code == 400
                            and not dropped_stream_options
                            and "stream_options" in request_body
                        ):
                            dropped_stream_options = True
                            request_body = {
                                k: v for k, v in request_body.items() if k != "stream_options"
                            }
                            continue
                        if using_images:
                            using_images = False
                            request_body = {
                                **request_body,
                                "messages": _build_chat_messages(
                                    packet,
                                    include_images=False,
                                    vision_fallback_note=True,
                                ),
                            }
                            continue
                        if status_code == 400:
                            fallback_res = await self.run_turn(packet, cancel_event)
                            if fallback_res.ok and fallback_res.raw_text:
                                on_chunk(fallback_res.raw_text)
                            return fallback_res

                    if status_code == 429:
                        return TurnResult.failure(
                            TurnError(
                                kind=AdapterErrorKind.USAGE_LIMIT,
                                message=f"Router usage limit (HTTP 429): {detail}",
                                status_code=429,
                                retryable=False,
                            )
                        )

                    if status_code >= 500:
                        last_error = TurnError(
                            kind=AdapterErrorKind.PROVIDER_ERROR,
                            message=f"Router server error (HTTP {status_code}): {detail}",
                            status_code=status_code,
                            retryable=True,
                        )
                    else:
                        return TurnResult.failure(
                            TurnError(
                                kind=AdapterErrorKind.PROVIDER_ERROR,
                                message=f"Router client error (HTTP {status_code}): {detail}",
                                status_code=status_code,
                                retryable=False,
                            )
                        )

                if emitted_chunks > 0:
                    return TurnResult.failure(last_error)

                if attempt < len(self._retry_delays):
                    delay = self._retry_delays[attempt]
                    cancelled, _ = await _await_or_cancel(self._sleep_fn(delay), cancel_event)
                    if cancelled:
                        return TurnResult.failure(
                            TurnError(kind=AdapterErrorKind.CANCELLED, message="Turn cancelled.")
                        )
                attempt += 1

        return TurnResult.failure(last_error)
