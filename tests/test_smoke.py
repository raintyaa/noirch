"""Baseline smoke tests for the Noirch package skeleton."""

from __future__ import annotations

import pytest

from noirch import __version__
from noirch.cli import main


def test_version_is_defined() -> None:
    assert __version__ == "0.1.0"


def test_cli_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--version"])
    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert f"noirch {__version__}" in captured.out
