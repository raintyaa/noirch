"""Unit tests for host configuration loading and secret redaction."""

from __future__ import annotations

from urllib.parse import quote

import pytest

from noirch.config import (
    DEFAULT_ROUTER_BASE_URL,
    ENV_ROUTER_API_KEY,
    ENV_ROUTER_BASE_URL,
    REDACTED,
    ConfigError,
    HostConfig,
    load_host_config,
    redact_secrets,
)


def test_load_host_config_defaults_when_env_unset() -> None:
    cfg = load_host_config(environ={})
    assert cfg.router_base_url == DEFAULT_ROUTER_BASE_URL
    assert cfg.router_api_key is None
    assert cfg.secrets() == ()


def test_load_host_config_custom_url_and_api_key() -> None:
    cfg = load_host_config(
        environ={
            ENV_ROUTER_BASE_URL: "http://127.0.0.1:9999/v1///",
            ENV_ROUTER_API_KEY: "  sk-test-key-123  ",
        }
    )
    assert cfg.router_base_url == "http://127.0.0.1:9999/v1"
    assert cfg.router_api_key == "sk-test-key-123"
    assert cfg.secrets() == ("sk-test-key-123",)


def test_require_api_key_rejects_missing_or_blank() -> None:
    with pytest.raises(ConfigError, match=ENV_ROUTER_API_KEY):
        load_host_config(environ={}, require_api_key=True)

    with pytest.raises(ConfigError, match=ENV_ROUTER_API_KEY):
        load_host_config(environ={ENV_ROUTER_API_KEY: "   "}, require_api_key=True)


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "not-a-url",
        "file:///etc/passwd",
        "ftp://example.com/v1",
        "http://",
    ],
)
def test_reject_invalid_router_urls(bad_url: str) -> None:
    with pytest.raises(ConfigError, match=ENV_ROUTER_BASE_URL):
        load_host_config(environ={ENV_ROUTER_BASE_URL: bad_url})


def test_host_config_repr_and_str_mask_api_key() -> None:
    secret = "sk-ultra-secret-value-456"
    cfg = HostConfig(router_base_url="http://127.0.0.1:20128/v1", router_api_key=secret)
    assert secret not in repr(cfg)
    assert secret not in str(cfg)
    assert REDACTED in repr(cfg)

    cfg_none = HostConfig(router_base_url="http://127.0.0.1:20128/v1", router_api_key=None)
    assert "router_api_key=None" in repr(cfg_none)


def test_redact_secrets_handles_raw_bearer_url_encoded_and_empty() -> None:
    secret = "sk-secret/key+abc=123"
    encoded = quote(secret, safe="")
    raw = f"Header Bearer {secret} and query token={encoded}"
    masked = redact_secrets(raw, [None, "", "key", secret])
    assert secret not in masked
    assert encoded not in masked
    assert masked == f"Header Bearer {REDACTED} and query token={REDACTED}"
