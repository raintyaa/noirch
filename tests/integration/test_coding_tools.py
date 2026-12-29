"""Integration tests for sandboxed filesystem, diff preview, and shell coding tools."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from noirch.tools import (
    ToolExecutionError,
    ToolSecurityError,
    execute_delete_file,
    execute_edit_file,
    execute_write_file,
    find_files,
    grep_search,
    list_dir,
    preview_edit_file,
    read_file,
    resolve_workspace_path,
    run_shell_command,
)


def test_sandbox_blocks_traversal_absolute_and_protected_db(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    root.mkdir()
    (root / ".noirch").mkdir()
    (root / ".noirch" / "state.db").write_bytes(b"db")

    with pytest.raises(ToolSecurityError):
        resolve_workspace_path(root, "../secret.txt")
    with pytest.raises(ToolSecurityError):
        resolve_workspace_path(root, str((tmp_path / "outside.txt").resolve()))
    with pytest.raises(ToolSecurityError):
        resolve_workspace_path(root, ".noirch/state.db", forbid_state_db=True)
    with pytest.raises(ToolSecurityError):
        resolve_workspace_path(root, ".noirch/state.db-wal", forbid_state_db=True)


def test_filesystem_inspect_search_edit_and_delete(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    (root / "src").mkdir(parents=True)
    (root / "node_modules" / "pkg").mkdir(parents=True)
    (root / "node_modules" / "pkg" / "skip.js").write_text("target_token", encoding="utf-8")
    target = root / "src" / "app.py"
    target.write_text("def greet():\n    return 'hello'\n\n# target_token\n", encoding="utf-8")

    listing = list_dir(root, ".", max_depth=3)
    assert listing.ok
    assert "src/" in listing.output
    assert "node_modules" not in listing.output

    content = read_file(root, "src/app.py", start_line=1, end_line=2)
    assert "   1: def greet():" in content.output
    assert "   2:     return 'hello'" in content.output
    assert "target_token" not in content.output

    found = find_files(root, "*.py")
    assert found.output.strip() == "src/app.py"

    literal = grep_search(root, "target_token")
    assert "src/app.py:4:" in literal.output
    assert "skip.js" not in literal.output

    regex_res = grep_search(root, r"return\s+'hello'", use_regex=True)
    assert "src/app.py:2:" in regex_res.output

    # Preview edit produces unified diff without modifying file.
    rel, diff, count = preview_edit_file(root, "src/app.py", "'hello'", "'world'")
    assert rel == "src/app.py"
    assert count == 1
    assert "-    return 'hello'" in diff
    assert "+    return 'world'" in diff
    assert "'hello'" in target.read_text(encoding="utf-8")

    # Ambiguous target fails without replace_all.
    execute_write_file(root, "dup.txt", "a\na\n")
    with pytest.raises(ToolExecutionError):
        preview_edit_file(root, "dup.txt", "a", "b", replace_all=False)

    edited = execute_edit_file(root, "dup.txt", "a", "b", replace_all=True)
    assert edited.ok
    assert (root / "dup.txt").read_text(encoding="utf-8") == "b\nb\n"

    deleted = execute_delete_file(root, "dup.txt")
    assert deleted.ok
    assert not (root / "dup.txt").exists()


@pytest.mark.asyncio
async def test_run_shell_command_strips_secrets_and_enforces_timeout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "proj"
    root.mkdir()
    monkeypatch.setenv("NOIRCH_ROUTER_API_KEY", "sk-secret-router-key-999")
    monkeypatch.setenv("NOIRCH_SERVER_TOKEN", "srv-secret-token-888")

    py = sys.executable
    cmd = (
        f'"{py}" -c "import os; '
        "print('KEY=' + str(os.environ.get('NOIRCH_ROUTER_API_KEY'))); "
        "print('TOK=' + str(os.environ.get('NOIRCH_SERVER_TOKEN'))); "
        "print('LEAK=sk-secret-router-key-999')\""
    )
    result = await run_shell_command(root, cmd, timeout_seconds=10)
    assert result.ok
    assert "KEY=None" in result.output
    assert "TOK=None" in result.output
    assert "sk-secret-router-key-999" not in result.output
    assert "[REDACTED]" in result.output

    timeout_res = await run_shell_command(
        root,
        f'"{py}" -c "import time; time.sleep(10)"',
        timeout_seconds=5,
    )
    assert not timeout_res.ok
    assert "timed out" in timeout_res.summary.lower()
