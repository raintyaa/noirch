"""Path-jailed filesystem inspection, search, diff preview, and atomic edit tools."""

from __future__ import annotations

import difflib
import fnmatch
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from noirch.tools.sandbox import (
    DEFAULT_IGNORED_DIRS,
    ToolExecutionError,
    ToolSecurityError,
    resolve_workspace_path,
    to_posix_rel,
    truncate_output,
)

MAX_READ_BYTES = 2_000_000
MAX_LIST_ENTRIES = 300
MAX_FIND_MATCHES = 200
MAX_GREP_MATCHES = 100


@dataclass(frozen=True)
class ToolExecResult:
    """Normalized execution result returned to the loop and audit events."""

    ok: bool
    tool: str
    summary: str
    output: str
    diff: str | None = None
    exit_code: int | None = None


@dataclass(frozen=True)
class DirectoryEntry:
    """Single file or directory entry for the desktop file browser."""

    name: str
    path: str
    kind: str
    size_bytes: int


def _is_binary_bytes(sample: bytes) -> bool:
    return b"\x00" in sample


def _read_utf8_file(path: Path) -> str:
    if not path.exists():
        raise ToolExecutionError(f"File not found: {path.name}")
    if not path.is_file():
        raise ToolExecutionError(f"Not a regular file: {path.name}")
    if path.stat().st_size > MAX_READ_BYTES:
        raise ToolExecutionError(f"File exceeds {MAX_READ_BYTES:,} byte limit: {path.name}")
    raw = path.read_bytes()
    if _is_binary_bytes(raw[:8192]):
        raise ToolExecutionError(f"Refusing to read binary file: {path.name}")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace")


def _atomic_write_utf8(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".noirch-edit-", suffix=path.suffix)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def build_unified_diff(rel_path: str, before: str, after: str) -> str:
    """Build a standard unified diff preview between two UTF-8 file states."""
    before_lines = before.splitlines(keepends=True)
    after_lines = after.splitlines(keepends=True)
    diff_lines = list(
        difflib.unified_diff(
            before_lines,
            after_lines,
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
            n=3,
        )
    )
    return "".join(diff_lines)


def list_directory_entries(root: Path, rel_path: str = ".") -> tuple[str, list[DirectoryEntry]]:
    """List immediate directory entries inside `root` for UI browsing."""
    target = resolve_workspace_path(root, rel_path, allow_root=True, forbid_state_db=False)
    if not target.is_dir():
        raise ToolExecutionError(f"Directory not found: {rel_path}")
    entries: list[DirectoryEntry] = []
    for child in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if child.is_dir() and child.name in {".git"}:
            continue
        if child.is_symlink() and not child.resolve().is_relative_to(root.resolve()):
            continue
        kind = "dir" if child.is_dir() else "file"
        size_bytes = child.stat().st_size if child.is_file() else 0
        entries.append(
            DirectoryEntry(
                name=child.name,
                path=to_posix_rel(root, child),
                kind=kind,
                size_bytes=size_bytes,
            )
        )
    return to_posix_rel(root, target), entries


def list_dir(root: Path, path: str = ".", max_depth: int = 2) -> ToolExecResult:
    """Return a bounded directory tree under `path` skipping common build/cache folders."""
    target = resolve_workspace_path(root, path, allow_root=True, forbid_state_db=False)
    if not target.is_dir():
        raise ToolExecutionError(f"Directory not found: {path}")
    depth_limit = max(1, min(max_depth, 5))
    lines: list[str] = []
    truncated = False

    def _walk(current: Path, depth: int) -> None:
        nonlocal truncated
        if depth > depth_limit or truncated:
            return
        try:
            children = sorted(current.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except OSError:
            return
        for child in children:
            if len(lines) >= MAX_LIST_ENTRIES:
                truncated = True
                return
            if child.is_dir() and child.name in DEFAULT_IGNORED_DIRS:
                continue
            if child.is_symlink() and not child.resolve().is_relative_to(root.resolve()):
                continue
            indent = "  " * (depth - 1)
            suffix = "/" if child.is_dir() else ""
            lines.append(f"{indent}{child.name}{suffix}")
            if child.is_dir():
                _walk(child, depth + 1)

    _walk(target, 1)
    rel = to_posix_rel(root, target)
    output = "\n".join(lines) if lines else "(empty directory)"
    if truncated:
        output += f"\n... [truncated at {MAX_LIST_ENTRIES} entries]"
    return ToolExecResult(
        ok=True,
        tool="list_dir",
        summary=f"Listed {len(lines)} entries in {rel}",
        output=output,
    )


def read_file(
    root: Path,
    path: str,
    start_line: int = 1,
    end_line: int = 300,
) -> ToolExecResult:
    """Read a line-numbered UTF-8 slice from a workspace file."""
    target = resolve_workspace_path(root, path, allow_root=False, forbid_state_db=False)
    content = _read_utf8_file(target)
    all_lines = content.splitlines()
    total = len(all_lines)
    if total == 0:
        rel = to_posix_rel(root, target)
        return ToolExecResult(
            ok=True,
            tool="read_file",
            summary=f"Read empty file {rel}",
            output="(empty file)",
        )

    start = max(1, start_line)
    end = min(total, max(start, end_line))
    if end - start + 1 > 500:
        end = start + 499

    numbered = [f"{idx:>4}: {all_lines[idx - 1]}" for idx in range(start, end + 1)]
    output, _ = truncate_output("\n".join(numbered))
    rel = to_posix_rel(root, target)
    return ToolExecResult(
        ok=True,
        tool="read_file",
        summary=f"Read {rel} lines {start}-{end} of {total}",
        output=output,
    )


def find_files(root: Path, pattern: str = "*", path: str = ".") -> ToolExecResult:
    """Find workspace files matching a glob pattern, ignoring build/cache directories."""
    target = resolve_workspace_path(root, path, allow_root=True, forbid_state_db=False)
    if not target.is_dir():
        raise ToolExecutionError(f"Directory not found: {path}")

    clean_pattern = pattern.strip() or "*"
    matches: list[str] = []
    truncated = False

    for dirpath, dirnames, filenames in os.walk(target):
        dirnames[:] = sorted(d for d in dirnames if d not in DEFAULT_IGNORED_DIRS)
        base = Path(dirpath)
        for filename in sorted(filenames):
            full = base / filename
            if full.is_symlink() and not full.resolve().is_relative_to(root.resolve()):
                continue
            rel = to_posix_rel(root, full)
            if fnmatch.fnmatch(filename, clean_pattern) or fnmatch.fnmatch(rel, clean_pattern):
                matches.append(rel)
                if len(matches) >= MAX_FIND_MATCHES:
                    truncated = True
                    break
        if truncated:
            break

    output = "\n".join(matches) if matches else "(no matching files)"
    if truncated:
        output += f"\n... [truncated at {MAX_FIND_MATCHES} files]"
    return ToolExecResult(
        ok=True,
        tool="find_files",
        summary=f"Found {len(matches)} files matching '{clean_pattern}'",
        output=output,
    )


def grep_search(
    root: Path,
    query: str,
    path: str = ".",
    *,
    use_regex: bool = False,
    glob: str = "*",
) -> ToolExecResult:
    """Search UTF-8 text files inside `root` for literal or regex matches."""
    if not query:
        raise ToolExecutionError("grep_search query must not be empty.")
    target = resolve_workspace_path(root, path, allow_root=True, forbid_state_db=False)
    if not target.exists():
        raise ToolExecutionError(f"Search path not found: {path}")

    compiled: re.Pattern[str] | None = None
    if use_regex:
        try:
            compiled = re.compile(query)
        except re.error as exc:
            raise ToolExecutionError(f"Invalid regex '{query}': {exc}") from exc

    files_to_scan: list[Path] = []
    if target.is_file():
        files_to_scan.append(target)
    else:
        clean_glob = glob.strip() or "*"
        for dirpath, dirnames, filenames in os.walk(target):
            dirnames[:] = sorted(d for d in dirnames if d not in DEFAULT_IGNORED_DIRS)
            base = Path(dirpath)
            for filename in sorted(filenames):
                full = base / filename
                if full.is_symlink() and not full.resolve().is_relative_to(root.resolve()):
                    continue
                rel = to_posix_rel(root, full)
                if fnmatch.fnmatch(filename, clean_glob) or fnmatch.fnmatch(rel, clean_glob):
                    files_to_scan.append(full)

    matches: list[str] = []
    truncated = False
    for file_path in files_to_scan:
        if file_path.stat().st_size > MAX_READ_BYTES:
            continue
        try:
            raw = file_path.read_bytes()
        except OSError:
            continue
        if _is_binary_bytes(raw[:4096]):
            continue
        text = raw.decode("utf-8", errors="replace")
        rel = to_posix_rel(root, file_path)
        for line_no, line in enumerate(text.splitlines(), start=1):
            hit = compiled.search(line) is not None if compiled is not None else query in line
            if hit:
                matches.append(f"{rel}:{line_no}: {line.strip()[:240]}")
                if len(matches) >= MAX_GREP_MATCHES:
                    truncated = True
                    break
        if truncated:
            break

    output = "\n".join(matches) if matches else "(no matches)"
    if truncated:
        output += f"\n... [truncated at {MAX_GREP_MATCHES} matches]"
    return ToolExecResult(
        ok=True,
        tool="grep_search",
        summary=f"Found {len(matches)} matches for '{query}'",
        output=output,
    )


def preview_write_file(root: Path, path: str, content: str) -> tuple[str, str]:
    """Validate target path and compute a unified diff preview before writing."""
    target = resolve_workspace_path(root, path, allow_root=False, forbid_state_db=True)
    if target.exists() and target.is_dir():
        raise ToolExecutionError(f"Cannot overwrite directory: {path}")
    if target.is_symlink():
        raise ToolSecurityError(f"Refusing to write through symlink: {path}")
    before = _read_utf8_file(target) if target.exists() else ""
    rel = to_posix_rel(root, target)
    diff = build_unified_diff(rel, before, content)
    return rel, diff


def execute_write_file(root: Path, path: str, content: str) -> ToolExecResult:
    """Atomically write UTF-8 file contents strictly inside `root`."""
    target = resolve_workspace_path(root, path, allow_root=False, forbid_state_db=True)
    rel, diff = preview_write_file(root, path, content)
    existed = target.exists()
    _atomic_write_utf8(target, content)
    verb = "Updated" if existed else "Created"
    return ToolExecResult(
        ok=True,
        tool="write_file",
        summary=f"{verb} {rel} ({len(content):,} chars)",
        output=f"{verb} {rel}.",
        diff=diff or None,
    )


def _compute_edit(
    root: Path,
    path: str,
    target_text: str,
    replacement: str,
    *,
    replace_all: bool = False,
) -> tuple[Path, str, str, str, int]:
    resolved = resolve_workspace_path(root, path, allow_root=False, forbid_state_db=True)
    if resolved.is_symlink():
        raise ToolSecurityError(f"Refusing to edit symlink: {path}")
    if not resolved.is_file():
        raise ToolExecutionError(f"File not found: {path}")
    if not target_text:
        raise ToolExecutionError("edit_file 'target' must not be empty.")

    before = _read_utf8_file(resolved)
    occurrences = before.count(target_text)
    if occurrences == 0:
        raise ToolExecutionError(f"Target text not found in {path}.")
    if occurrences > 1 and not replace_all:
        raise ToolExecutionError(
            f"Target text matched {occurrences} locations in {path}. "
            "Provide more context or set replace_all=true."
        )

    after = (
        before.replace(target_text, replacement)
        if replace_all
        else before.replace(target_text, replacement, 1)
    )
    rel = to_posix_rel(root, resolved)
    diff = build_unified_diff(rel, before, after)
    count = occurrences if replace_all else 1
    return resolved, rel, after, diff, count


def preview_edit_file(
    root: Path,
    path: str,
    target_text: str,
    replacement: str,
    *,
    replace_all: bool = False,
) -> tuple[str, str, int]:
    """Validate an exact replacement edit and return `(rel_path, diff, count)`."""
    _resolved, rel, _after, diff, count = _compute_edit(
        root, path, target_text, replacement, replace_all=replace_all
    )
    return rel, diff, count


def execute_edit_file(
    root: Path,
    path: str,
    target_text: str,
    replacement: str,
    *,
    replace_all: bool = False,
) -> ToolExecResult:
    """Apply a validated exact replacement edit atomically."""
    resolved, rel, after, diff, count = _compute_edit(
        root, path, target_text, replacement, replace_all=replace_all
    )
    _atomic_write_utf8(resolved, after)
    return ToolExecResult(
        ok=True,
        tool="edit_file",
        summary=f"Edited {rel} ({count} replacement{'s' if count != 1 else ''})",
        output=f"Applied {count} replacement(s) to {rel}.",
        diff=diff or None,
    )


def preview_delete_file(root: Path, path: str) -> tuple[str, str]:
    """Validate deletion target and return a deletion diff preview."""
    resolved = resolve_workspace_path(root, path, allow_root=False, forbid_state_db=True)
    if resolved.is_symlink():
        raise ToolSecurityError(f"Refusing to delete symlink: {path}")
    if not resolved.exists():
        raise ToolExecutionError(f"File not found: {path}")
    if not resolved.is_file():
        raise ToolExecutionError(f"Refusing to delete directory: {path}")
    rel = to_posix_rel(root, resolved)
    try:
        before = _read_utf8_file(resolved)
        diff = build_unified_diff(rel, before, "")
    except ToolExecutionError:
        diff = f"--- a/{rel}\n+++ /dev/null\n(binary file deletion)\n"
    return rel, diff


def execute_delete_file(root: Path, path: str) -> ToolExecResult:
    """Delete a regular file strictly inside `root`."""
    resolved = resolve_workspace_path(root, path, allow_root=False, forbid_state_db=True)
    rel, diff = preview_delete_file(root, path)
    resolved.unlink()
    return ToolExecResult(
        ok=True,
        tool="delete_file",
        summary=f"Deleted {rel}",
        output=f"Deleted {rel}.",
        diff=diff or None,
    )
