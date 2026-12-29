"""Path confinement, ignored directory rules, and output truncation for coding tools."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

DEFAULT_IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        "target",
        "dist",
        "build",
        ".noirch",
    }
)

_PROTECTED_DB_NAMES: frozenset[str] = frozenset(
    {
        "state.db",
        "state.db-wal",
        "state.db-shm",
    }
)


class ToolSecurityError(ValueError):
    """Raised when a tool call tries to escape the workspace or touch protected files."""


class ToolExecutionError(ValueError):
    """Raised when a tool call has invalid arguments or fails validation."""


def resolve_workspace_path(
    root: Path,
    rel_path: str,
    *,
    allow_root: bool = False,
    forbid_state_db: bool = True,
) -> Path:
    """Resolve `rel_path` strictly inside `root`, rejecting escapes and protected DB writes."""
    if "\x00" in rel_path:
        raise ToolSecurityError("Path must not contain null bytes.")

    cleaned = rel_path.strip()
    root_resolved = root.resolve()

    if not cleaned or cleaned == ".":
        if allow_root:
            return root_resolved
        raise ToolSecurityError("Path must point to a file or subdirectory inside the workspace.")

    if cleaned.startswith(("/", "\\")) or Path(cleaned).is_absolute():
        raise ToolSecurityError(f"Absolute path is not allowed: '{rel_path}'.")
    if ":" in cleaned:
        raise ToolSecurityError(f"Drive-prefixed path is not allowed: '{rel_path}'.")

    posix_parts = PurePosixPath(cleaned.replace("\\", "/")).parts
    if ".." in posix_parts:
        raise ToolSecurityError(f"Parent traversal ('..') is not allowed: '{rel_path}'.")

    candidate = root_resolved / cleaned
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root_resolved):
        raise ToolSecurityError(f"Path escapes workspace root: '{rel_path}'.")

    if forbid_state_db:
        rel_parts = resolved.relative_to(root_resolved).parts
        if (
            len(rel_parts) == 2
            and rel_parts[0] == ".noirch"
            and rel_parts[1] in _PROTECTED_DB_NAMES
        ):
            raise ToolSecurityError(
                f"Refusing to modify protected orchestrator database: '{rel_path}'."
            )

    return resolved


def to_posix_rel(root: Path, path: Path) -> str:
    """Return a clean forward-slash relative path inside `root`."""
    rel = path.resolve().relative_to(root.resolve())
    text = rel.as_posix()
    return text if text else "."


def truncate_output(text: str, max_chars: int = 16_000) -> tuple[str, bool]:
    """Bound tool output size so context packets remain responsive."""
    if len(text) <= max_chars:
        return text, False
    marker = f"\n... [truncated {len(text) - max_chars:,} chars]"
    keep = max(max_chars - len(marker), 0)
    return f"{text[:keep]}{marker}", True
