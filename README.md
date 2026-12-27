# Noirch

**Noirch** is a lightweight, clean-room Python multi-agent orchestrator designed for structured peer-to-peer agent collaboration with crash-safe SQLite checkpointing and human-in-the-loop approval gates.

## Key Design Principles

- **Modular Workspaces:** Keep agent personas, prompts, and limits inside external project folders (`workspace.yaml` + `agents/*.md`) while the orchestrator core stays project-agnostic.
- **Peer-to-Peer Shared Channel:** Agents collaborate through strict Pydantic-validated JSON actions (`assign`, `reply`, `transfer`, `final`) with bounded context packets and enforced turn/hop limits — no token-heavy "boss agent" required.
- **Human-in-the-Loop by Default:** The orchestrator deterministically intercepts final deliverables, optional handoffs, and turn/hop limits in `supervised` mode so you can approve, reject with revision feedback, extend limits, or cancel directly.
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

On Windows PowerShell, persist the host API key in your user environment without writing it into any workspace file:

```powershell
[Environment]::SetEnvironmentVariable("NOIRCH_ROUTER_API_KEY", "<your-router-api-key>", "User")
```

### CLI Usage

```bash
# Validate workspace schema, path confinement, and model IDs against the router
uv run noirch check examples/demo-workspace
uv run noirch check examples/demo-workspace --skip-model-check

# Start a new supervised run (prompts for approvals interactively)
uv run noirch run examples/demo-workspace "Draft a rollout checklist"

# Resume a paused task or re-prompt a pending approval after interruption
uv run noirch resume examples/demo-workspace <task-id>

# Read-only inspection and cancellation
uv run noirch status examples/demo-workspace [task-id]
uv run noirch transcript examples/demo-workspace <channel-id>
uv run noirch cancel examples/demo-workspace <task-id>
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
