"""Loopback bind, per-boot bearer token, and Origin allowlist enforcement."""

from __future__ import annotations

import os
import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass

from noirch.config import REDACTED

ALLOWED_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost"})
ENV_SERVER_TOKEN = "NOIRCH_SERVER_TOKEN"
ALLOWED_ORIGIN_REGEX = (
    r"^(?:tauri://localhost|https?://tauri\.localhost|"
    r"http://(?:127\.0\.0\.1|localhost)(?::\d{1,5})?)$"
)
_ALLOWED_ORIGIN_RE = re.compile(ALLOWED_ORIGIN_REGEX)


@dataclass(frozen=True)
class ServerConfig:
    """Configuration for the local Noirch control plane daemon."""

    host: str = "127.0.0.1"
    port: int = 8765
    token: str = ""
    token_from_env: bool = False

    def __post_init__(self) -> None:
        if self.host not in ALLOWED_LOOPBACK_HOSTS:
            allowed = ", ".join(sorted(ALLOWED_LOOPBACK_HOSTS))
            raise ValueError(
                f"Refusing to bind noirch serve to non-loopback host '{self.host}'. "
                f"Allowed hosts: {allowed}."
            )
        if not (0 <= self.port <= 65535):
            raise ValueError(f"Invalid port {self.port}: must be between 0 and 65535.")
        if not self.token:
            raise ValueError("Server token must not be empty.")

    def __repr__(self) -> str:
        return (
            f"ServerConfig(host={self.host!r}, port={self.port!r}, "
            f"token={REDACTED!r}, token_from_env={self.token_from_env!r})"
        )


def build_server_config(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    environ: Mapping[str, str] | None = None,
) -> ServerConfig:
    """Build a loopback-only ServerConfig with an env-provided or ephemeral token."""
    env = environ if environ is not None else os.environ
    raw_token = env.get(ENV_SERVER_TOKEN)
    cleaned = raw_token.strip() if raw_token is not None else ""
    if cleaned:
        return ServerConfig(host=host, port=port, token=cleaned, token_from_env=True)
    return ServerConfig(
        host=host,
        port=port,
        token=secrets.token_urlsafe(32),
        token_from_env=False,
    )


def is_allowed_origin(origin: str | None) -> bool:
    """Return True for non-browser requests (`origin is None`) or allowlisted local origins."""
    if origin is None:
        return True
    return _ALLOWED_ORIGIN_RE.match(origin) is not None


def _extract_bearer_token(header_value: str | None) -> str | None:
    if not header_value:
        return None
    scheme, sep, token = header_value.partition(" ")
    if not sep or scheme.lower() != "bearer":
        return None
    cleaned = token.strip()
    return cleaned if cleaned else None


def verify_bearer_token(header_value: str | None, expected_token: str) -> bool:
    """Verify an HTTP `Authorization: Bearer <token>` header in constant time."""
    provided = _extract_bearer_token(header_value)
    if provided is None or not expected_token:
        return False
    return secrets.compare_digest(provided, expected_token)


def verify_ws_token(
    header_value: str | None,
    query_token: str | None,
    expected_token: str,
) -> bool:
    """Verify a WebSocket token supplied via Bearer header or `?token=` query param."""
    if verify_bearer_token(header_value, expected_token):
        return True
    if not query_token or not expected_token:
        return False
    return secrets.compare_digest(query_token, expected_token)
