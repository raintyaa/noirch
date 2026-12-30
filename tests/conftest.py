"""Shared pytest fixtures isolating tests from the user's real NOIRCH_HOME."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_noirch_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep recent workspaces and scratchpad files out of %LOCALAPPDATA%\\noirch."""
    monkeypatch.setenv("NOIRCH_HOME", str(tmp_path / "noirch-home"))
