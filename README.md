# Noirch

**Noirch** is a lightweight, clean-room Python multi-agent orchestrator designed for structured peer-to-peer agent collaboration with crash-safe SQLite checkpointing and human-in-the-loop approval gates.

## Key Design Principles

- **Modular Workspaces:** Keep agent personas, prompts, and limits inside external project folders (`workspace.yaml` + `agents/*.md`) while the orchestrator core stays project-agnostic.
- **Peer-to-Peer Shared Channel:** Agents collaborate through strict Pydantic-validated JSON directives (`handoff`, `final`, `ask_human`) with bounded context packets and enforced turn/hop limits — no token-heavy "boss agent" required.
- **Human-in-the-Loop by Default:** The orchestrator deterministically intercepts final artifacts, clarifying questions, and turn limits in `supervised` mode so you can approve, reject, or send revision feedback directly.
- **Crash-Safe SQLite WAL State:** Append-only `events` plus durable `channels`, `tasks`, `messages`, and `approvals` tables enable safe pause, resume, and startup crash recovery with zero external database servers.
- **Centralized OpenAI-Compatible Routing:** Connects via host-configured `NOIRCH_ROUTER_BASE_URL` (default `http://127.0.0.1:20128/v1`) and validates configured model routes at startup.
- **Commercial-Safe (MIT):** Built cleanly from scratch with minimal permissive Python dependencies (`httpx`, `pydantic`, `pyyaml`).

## Quickstart

Requires **Python 3.12+**.

### Using `uv` (Recommended)

```bash
uv sync
uv run noirch --version
```

### Using Standard `venv` + `pip`

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -e .
noirch --version
```

### Host Configuration

Copy `.env.example` to `.env` or set environment variables on the host (external `workspace.yaml` files are never allowed to override router URLs or secrets):

```bash
NOIRCH_ROUTER_BASE_URL=http://127.0.0.1:20128/v1
NOIRCH_ROUTER_API_KEY=
```

## Development Checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run basedpyright
uv run pytest
```

## Architecture & Roadmap

See [`docs/mvp-design.md`](docs/mvp-design.md) for the full v1.0 specification and planned v1.1 extensions (authenticated local HTTP/WebSocket control plane, headless CLI adapters, optional git worktree isolation, and remote bridges).

## License

[MIT](LICENSE)
