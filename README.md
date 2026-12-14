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

## Desktop Workbench (v1.1)

Noirch ships with a React + TypeScript desktop workbench (`desktop/`) wrapped in a native **Tauri 2 / Rust** Windows shell (`desktop/src-tauri/`). The shell spawns `noirch serve` on a free loopback port (`127.0.0.1`) with an ephemeral per-boot `NOIRCH_SERVER_TOKEN` (never written to disk) and shuts it down cleanly on window exit.

### Local Dev (Browser + `noirch serve`)

```powershell
# Terminal 1 — authenticated local control plane
uv run noirch serve examples/demo-workspace --host 127.0.0.1 --port 8765

# Terminal 2 — Vite React UI (http://127.0.0.1:5173)
npm --prefix desktop run dev
```

### Native Desktop Dev & Build (Tauri 2 / Rust)

Requires **Rust** (`stable-x86_64-pc-windows-msvc`), **Visual Studio C++ Build Tools (MSVC)**, and **WebView2** on Windows.

```powershell
# Run desktop workbench in dev mode
npm --prefix desktop run tauri:dev

# Build standalone Windows executable without installer bundling
npm --prefix desktop run tauri:build -- --no-bundle
# Output: desktop/src-tauri/target/release/noirch.exe
```

When launching `noirch.exe` outside the repository root, point it to a workspace folder via `NOIRCH_WORKSPACE` (or `--workspace <path>`). Optionally override the Python CLI path via `NOIRCH_BIN`.

## Development Checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run basedpyright
uv run pytest
npm --prefix desktop run typecheck
npm --prefix desktop run test
npm --prefix desktop run build
cargo test --manifest-path desktop/src-tauri/Cargo.toml
```

## Architecture & Roadmap

See [`docs/mvp-design.md`](docs/mvp-design.md) for the full v1.0 specification and [`docs/v1.1-desktop-design.md`](docs/v1.1-desktop-design.md) for the v1.1 desktop workbench architecture and security contract. Planned v1.2+ extensions include 2D/3D agent visualization, headless CLI adapters, optional git worktree isolation, and remote bridges.

## License

[MIT](LICENSE)
