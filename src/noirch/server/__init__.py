"""Authenticated localhost-only FastAPI + WebSocket control plane for Noirch."""

from noirch.server.app import create_app
from noirch.server.security import (
    ALLOWED_LOOPBACK_HOSTS,
    ENV_SERVER_TOKEN,
    ServerConfig,
    build_server_config,
    is_allowed_origin,
    verify_bearer_token,
    verify_ws_token,
)
from noirch.server.service import OrchestratorService

__all__ = [
    "ALLOWED_LOOPBACK_HOSTS",
    "ENV_SERVER_TOKEN",
    "OrchestratorService",
    "ServerConfig",
    "build_server_config",
    "create_app",
    "is_allowed_origin",
    "verify_bearer_token",
    "verify_ws_token",
]
