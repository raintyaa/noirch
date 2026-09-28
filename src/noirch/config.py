"""Host-level router configuration and secret redaction utilities."""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from urllib.parse import quote, urlparse

DEFAULT_ROUTER_BASE_URL = "http://127.0.0.1:20128/v1"
REDACTED = "[REDACTED]"
ENV_ROUTER_BASE_URL = "NOIRCH_ROUTER_BASE_URL"
ENV_ROUTER_API_KEY = "NOIRCH_ROUTER_API_KEY"


class ConfigError(ValueError):
    """Raised when host-level environment configuration is invalid or incomplete."""


@dataclass(frozen=True)
class HostConfig:
    """Router connection settings owned strictly by the host environment."""

    router_base_url: str
    router_api_key: str | None = None

    def __repr__(self) -> str:
        key_repr = repr(REDACTED) if self.router_api_key is not None else "None"
        return f"HostConfig(router_base_url={self.router_base_url!r}, router_api_key={key_repr})"

    def secrets(self) -> tuple[str, ...]:
        """Return non-empty secret values that must be redacted from logs and storage."""
        if self.router_api_key:
            return (self.router_api_key,)
        return ()


def _validate_router_url(raw_url: str) -> str:
    cleaned = raw_url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ConfigError(f"Invalid {ENV_ROUTER_BASE_URL}: expected an http:// or https:// URL.")
    return cleaned


def load_host_config(
    *,
    environ: Mapping[str, str] | None = None,
    require_api_key: bool = False,
) -> HostConfig:
    """Load host router configuration exclusively from environment variables."""
    env = environ if environ is not None else os.environ
    raw_url = env.get(ENV_ROUTER_BASE_URL, DEFAULT_ROUTER_BASE_URL)
    base_url = _validate_router_url(raw_url)

    raw_key = env.get(ENV_ROUTER_API_KEY)
    api_key = raw_key.strip() if raw_key is not None else ""
    normalized_key: str | None = api_key if api_key else None

    if require_api_key and normalized_key is None:
        raise ConfigError(f"{ENV_ROUTER_API_KEY} must be set on the host environment.")

    return HostConfig(router_base_url=base_url, router_api_key=normalized_key)


def redact_secrets(text: str, secrets: Sequence[str | None]) -> str:
    """Replace raw and URL-encoded secret values in `text` with `[REDACTED]`."""
    candidates: set[str] = set()
    for secret in secrets:
        if not secret:
            continue
        candidates.add(secret)
        encoded = quote(secret, safe="")
        if encoded != secret:
            candidates.add(encoded)

    if not candidates:
        return text

    redacted = text
    for needle in sorted(candidates, key=len, reverse=True):
        redacted = redacted.replace(needle, REDACTED)
    return redacted
