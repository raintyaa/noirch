# AGENTS.md — Noirch Engineering Guidelines

This repository implements **Noirch**, a lightweight, clean-room Python multi-agent orchestrator licensed under MIT. Follow these project-wide rules whenever proposing designs, editing code, or pushing commits.

---

## 1. Clean-Room & Licensing Boundary

- Write all code from scratch in Python using permissive dependencies (MIT / BSD / Apache-2.0).
- Never copy or port source code from non-commercial or third-party repositories.
- Never commit private local notes (`CONTEXT.md`), local agent configs (`.agents/`), secrets (`.env*`), or SQLite runtime databases (`*.db*`).

---

## 2. Core Architecture Invariants

1. **Functional Core / Imperative Shell:**
   - `src/noirch/domain/` must stay pure Python with **zero I/O** (no network, no filesystem, no SQLite, no clock randomness without explicit injection).
   - Side effects live exclusively in `adapters/`, `store/`, `workspace/`, and `runtime/`.
2. **SQLite WAL Discipline:**
   - Every connection must enable `PRAGMA journal_mode=WAL`, `PRAGMA synchronous=NORMAL`, `PRAGMA foreign_keys=ON`, and `PRAGMA busy_timeout=5000`.
   - Every write transaction must use `BEGIN IMMEDIATE`.
   - Never run LLM HTTP calls, subprocesses, or blocking external I/O inside a database transaction.
3. **Workspace Trust Boundary & Secret Redaction:**
   - External `workspace.yaml` files must **never** specify router endpoints (`base_url`), API keys, or arbitrary `isolation.base_dir` (reject forbidden fields in `workspace/loader.py`). Router configuration comes strictly from host environment variables (`NOIRCH_ROUTER_BASE_URL`, `NOIRCH_ROUTER_API_KEY`).
   - Never persist or log API keys in SQLite (`<workspace>/.noirch/state.db`), events, transcripts, or error messages (always redact via `config.py`).
   - Resolve every workspace path (`prompt_file`) with `Path.resolve()` and enforce `is_relative_to(workspace_root)` to prevent path or symlink traversal. Cap prompt files at 20,000 characters.
4. **Orchestrator-Enforced Approval Gate:**
   - Human approval gates are enforced deterministically by orchestrator state transitions (`final` deliverables, `ask_human`, `max_turns`/`max_hops` limits, schema failure after retry) — never left to an agent's discretion.
   - v1.0 runs strictly in `supervised` mode as a single-process CLI.
5. **Capability-Based Worker Adapters:**
   - Core orchestration inspects declared adapter capabilities, never vendor or provider names.
   - Keep Noirch `task_id` / `channel_id` as primary keys.
   - Classify HTTP `429` as `usage_limit` and pause the task immediately instead of retrying in a tight loop.
6. **Lean Scope:**
   - Keep v1.0 strictly within `docs/mvp-design.md`. Do not add FastAPI/WebSockets, headless CLI subprocess adapters, git worktrees, or domain-specific content workflows until v1.0 acceptance criteria pass.

---

## 3. Toolchain & Mandatory Verification

Manage dependencies and commands with `uv` (PEP 621 `pyproject.toml`):

```powershell
uv sync
uv run ruff check .
uv run ruff format --check .
uv run basedpyright
uv run pytest
```

Never report a task or slice as complete without running the relevant checks above and observing passing output.

---

## 4. Git & GitHub Workflow (`raintyaa/noirch`)

- **Never commit untested code:** run lint, typecheck, and tests before committing.
- **Branching:** develop features and slices on dedicated branches (`feat/<name>`, `fix/<name>`, `docs/<name>`, `refactor/<name>`), then merge into `main` once verified.
- **Conventional Commits:** use semantic prefixes (`feat:`, `fix:`, `docs:`, `refactor:`, `chore:`, `test:`) with concise, intent-focused messages.
- **Remote:** `https://github.com/raintyaa/noirch.git` (default branch `main`).
