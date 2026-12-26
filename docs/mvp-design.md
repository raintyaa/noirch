# Noirch v1.0 MVP Design Specification

> **Status:** Revision 2 — approved baseline, ready for implementation.  
> **Approach:** Clean-room Python design (MIT License, commercial-safe). Peer-to-peer shared-channel coordination plus orchestrator-enforced approval gates and capability-based worker adapters. No third-party source code copied.

---

## 1. Identity & Public Repo Hygiene

* **GitHub Repository:** `raintyaa/noirch`
* **Python Package / CLI:** `noirch`
* **License:** MIT (`LICENSE` at repo root)
* **Local-Only Exclusions (`.gitignore`):**
  * `CONTEXT.md`, `.agents/`, `/mvp_design.md` (local drafts and local editor/agent rules, including third-party files that cannot be relicensed under MIT)
  * `.env`, `.env.*` (except `.env.example`)
  * `.venv/`, `*.db`, `*.db-wal`, `*.db-shm`, `.noirch/`, `outputs/`
* Public documentation (`README.md`, `docs/mvp-design.md`, `AGENTS.md`) never contains personal paths, subscription details, or API keys.

---

## 2. Scope

### In Scope for v1.0
1. **Workspace loader with a strict trust boundary:** loads `workspace.yaml` + `agents/<id>.md` from an external folder while keeping the core engine project-agnostic.
2. **SQLite WAL store (5 tables):** state tables + append-only `events`, atomic task claims, `command_id` idempotency, and startup crash recovery. Zero network/LLM I/O inside DB transactions.
3. **Peer-to-peer `MessageBus`:** deterministic human routing (`@agent_id`), single task owner, explicit JSON agent actions (`assign`, `reply`, `transfer`, `final`), strict sender attribution, `max_turns` / `max_hops` guards with human escalation, and bounded context packets.
4. **Capability-based worker adapters:** `RouterAPIAdapter` (OpenAI-compatible router at `NOIRCH_ROUTER_BASE_URL`) and `FakeWorkerAdapter` (deterministic offline test double).
5. **Orchestrator-enforced approval gate:** `supervised` mode only, with `approve`, `reject-with-feedback`, and `cancel`.
6. **CLI control surface (`noirch`):** `check`, `run`, `resume`, `status`, `transcript`, `cancel`. Approvals are prompted interactively in the terminal.
7. **Folder isolation:** each root task writes approved artifacts strictly to `<workspace>/outputs/<task-id>/`. Only the orchestrator writes files.
8. **Startup model validation:** agent model IDs are checked against `GET /v1/models` on startup (and via `noirch check`).

### Deferred to v1.1+ (Pre-Specified in Section 8)
* Local authenticated FastAPI server + `/ws/events` stream (for Web UI, 2D/3D visualization, Telegram Bridge).
* `HeadlessCLIAdapter` (`opencode` / `claude` / `codex`).
* `worktree` isolation mode for coding workspaces.
* Opt-in `auto_accept` / `full_access` permission modes.

### Non-Goals
* No Electron wrapper, embedded browser, or Computer Use driver.
* No domain-specific content workflows (e.g., TikTok / Remotion / Manim — separate workspace project).
* No cloud sync or multi-user authentication server.

---

## 3. Security Model

| Threat | Mitigation in v1.0 |
| :--- | :--- |
| **Untrusted agent output** (hallucination, prompt injection) | Agents only return validated JSON. They cannot execute commands or write files directly. The orchestrator decides every side effect and enforces gates by action type, never by agent request. |
| **Untrusted workspace config** | `workspace.yaml` cannot set router URLs, API keys, or arbitrary output paths (forbidden fields rejected). All paths are resolved via `Path.resolve()` and must stay inside `workspace_root` (rejecting `..`, absolute paths, and escaping symlinks). Prompt files are capped at `20,000` characters. |
| **Secret leakage** | Router URL and key come exclusively from host environment variables. The key is never written to SQLite, events, transcripts, logs, or error messages (redacted via `config.py`). An automated test greps the DB to prove it. |
| **Local network / browser attacks** | No listening socket in v1.0. |
| **Runaway cost / infinite loops** | `max_turns_per_task` and `max_hops_per_request` escalate to a human `limit_reached` gate. Retries are capped. HTTP `429` pauses the task instead of retrying. |
| **Public repo exposure** | `.gitignore` verified via `git status` before initial push. |

**Host Environment Variables:**
* `NOIRCH_ROUTER_BASE_URL` (default: `http://127.0.0.1:20128/v1`)
* `NOIRCH_ROUTER_API_KEY` (optional/required depending on upstream router; redacted everywhere)

---

## 4. Architecture & Process Model

```mermaid
flowchart LR
    Human["Human (noirch CLI)"] --> Runtime["Runtime Loop"]
    WS["Workspace (workspace.yaml + agents/*.md)"] --> Loader["Loader + Trust Boundary"]
    Loader --> Runtime

    subgraph Core["Pure Domain Core (Zero I/O)"]
        Router["Deterministic Router"]
        Guards["Turn / Hop Guards"]
        Policy["Approval Policy"]
        Packets["Context Packet Builder"]
    end

    Runtime --> Core
    Core --> Store["SQLite WAL (state tables + events, atomic tx)"]
    Runtime --> Adapter["RouterAPIAdapter"]
    Adapter --> RouterAPI["OpenAI-Compatible Router (:20128/v1)"]
    Adapter -. "validated AgentOutput / classified error" .-> Runtime
    Policy -- "gate required" --> Prompt["Terminal approval prompt"]
    Prompt -. "approve / reject + feedback / cancel" .-> Runtime
    Runtime --> Outputs["outputs/<task-id>/ (written only after approval)"]
```

**Process model:** One `noirch run` or `noirch resume` process drives a task tree. Tasks are claimed via an atomic `UPDATE tasks SET status='running' ... WHERE id=? AND status='queued'`, preventing two processes on the same database from running the same task. Read-only commands (`status`, `transcript`) are concurrently safe under WAL.

---

## 5. Project Structure & Dependencies

* **Python:** `>=3.12` (managed with `uv` + standard PEP 621 `pyproject.toml` and `uv.lock`).
* **Runtime Dependencies (3 permissive packages):** `httpx`, `pydantic`, `pyyaml`.
* **Stdlib:** `sqlite3`, `asyncio`, `argparse`, `uuid`, `pathlib`, `dataclasses`, `json`.
* **Dev Dependencies:** `pytest`, `pytest-asyncio`, `ruff`, `basedpyright`.

```text
noirch/
├── AGENTS.md
├── LICENSE
├── README.md
├── pyproject.toml
├── uv.lock
├── .env.example
├── .gitignore
├── docs/
│   └── mvp-design.md
├── examples/
│   └── demo-workspace/
│       ├── workspace.yaml
│       └── agents/
│           ├── strategist.md
│           └── critic.md
├── src/noirch/
│   ├── __init__.py
│   ├── config.py           # Host env vars (NOIRCH_ROUTER_*), redaction helper
│   ├── domain/             # Pure Functional Core (zero I/O)
│   │   ├── models.py       # Channel, Message, Task, Approval, AgentSpec
│   │   ├── output.py       # AgentOutput JSON schema (Pydantic)
│   │   ├── routing.py      # Human @mention routing + agent action routing
│   │   ├── guards.py       # Turn/hop limits
│   │   ├── policy.py       # Orchestrator-enforced approval gate decisions
│   │   └── packets.py      # Bounded context packet builder
│   ├── store/
│   │   ├── db.py           # WAL PRAGMAs, BEGIN IMMEDIATE, user_version migrations
│   │   └── repository.py   # Atomic state change + event append, task claims
│   ├── workspace/
│   │   ├── loader.py       # Schema validation + path confinement + 20k prompt cap
│   │   └── isolation.py    # Confined outputs/<task-id>/ writer
│   ├── adapters/
│   │   ├── base.py         # WorkerAdapter Protocol, Capabilities, TurnResult
│   │   ├── router_api.py   # OpenAI-compatible router adapter (retries, 429, redaction)
│   │   └── fake.py         # Deterministic test double
│   ├── runtime/
│   │   ├── loop.py         # Claim -> packet -> adapter -> validate -> commit
│   │   └── recovery.py     # Startup reconciliation
│   └── cli.py              # `noirch` CLI entry point
└── tests/
    ├── unit/
    ├── integration/
    └── e2e/
```

---

## 6. Core Technical Contracts

### A. SQLite Schema (`PRAGMA user_version = 1`)
Every connection runs `PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000;`. All writes use `BEGIN IMMEDIATE`. Each state transition and its event commit in the same transaction. Database path: `<workspace>/.noirch/state.db`.

| Table | Purpose | Key Columns |
| :--- | :--- | :--- |
| `channels` | One shared channel per root request | `id`, `workspace_name`, `lead_agent_id`, `status`, `created_at` |
| `tasks` | Single-owner task tree and work queue | `id`, `channel_id`, `parent_task_id`, `owner_agent_id`, `status`, `turn_count`, `hop_count`, `attempts`, `last_error`, `isolation_path`, `updated_at` |
| `messages` | Channel transcript | `id`, `channel_id`, `task_id`, `author_kind` (`human`/`agent`/`system`), `author_id`, `reply_to_id`, `content`, `command_id` (UNIQUE), `created_at` |
| `approvals` | Orchestrator-enforced gate records | `id`, `task_id`, `agent_id`, `action_kind` (`finalize`/`handoff`/`limit_reached`), `summary`, `payload_json`, `status` (`pending`/`approved`/`rejected`/`cancelled`), `feedback`, `created_at`, `resolved_at` |
| `events` | Append-only audit log (v1.1 WebSocket source) | `seq` (autoincrement), `event_id` (unique), `channel_id`, `task_id`, `type`, `payload_json`, `created_at` |

* **Task statuses:** `queued`, `running`, `waiting_subtask`, `waiting_approval`, `paused`, `completed`, `cancelled`, `failed`.
* **Idempotency:** human commands use a CLI-generated `command_id`; agent turns commit with `command_id = "<task_id>:turn:<turn_count>"`. Duplicate inserts hit the `UNIQUE` constraint and become no-ops.
* **Crash recovery (on every `run`/`resume` start):** tasks left in `running` become `paused` with `last_error = "interrupted"`. Pending approvals stay pending and are re-prompted. Nothing re-runs automatically without explicit `noirch resume`.

### B. `workspace.yaml`
```yaml
version: 1
name: demo-workspace
lead_agent: strategist

approval_on:            # orchestrator-enforced; limit_reached is always on
  - finalize            # allowed: finalize, handoff

limits:
  max_turns_per_task: 8
  max_hops_per_request: 4
  packet_char_budget: 60000
  turn_timeout_seconds: 120

agents:
  - id: strategist
    name: Strategist
    role: Designs plans and coordinates deliverables
    prompt_file: agents/strategist.md
    model: ag/gemini-4-neon-high     # validated against GET /v1/models
  - id: critic
    name: Critic
    role: Reviews drafts, identifies gaps, proposes concrete revisions
    prompt_file: agents/critic.md
    model: ag/claude-sonnet-5-5
```
Forbidden fields (`router`, `base_url`, `api_key`, `isolation.base_dir`) are rejected by the loader.

### C. Agent Output Contract
Every agent turn must return this JSON (instructed via system prompt, validated with Pydantic):
```json
{
  "reply": "Message visible in the channel",
  "action": "assign | reply | transfer | final",
  "target": "critic",
  "artifacts": [{ "name": "plan.md", "content": "..." }]
}
```
* `assign`: delegate a subtask to `target`; the parent owner moves to `waiting_subtask`.
* `reply`: return the result to the agent that assigned the subtask; control returns to the parent owner.
* `transfer`: hand ownership of the current task to `target`.
* `final`: the owner proposes completion; `artifacts` are proposals written by the orchestrator only after human approval.
* `target` must be an existing agent ID different from the sender. Artifact names must be plain filenames (no path separators or `..`).
* Invalid JSON gets **1 automatic repair retry** with the Pydantic validation error included; a second failure pauses the task.
* Only `reply` is forwarded to teammates; raw model output and internal reasoning are never forwarded.

### D. Routing & Guards
* **Human messages:** `@agent_id` routes to that agent; replying to an active task routes to its owner; anything else routes to `lead_agent`.
* **Agent messages:** routed strictly via `action` / `target` (never by parsing `@mention` from free text).
* **Attribution in packets:** `[Human]`, `[Teammate <name>]`, `[System]`.
* **Limits:** reaching `max_turns_per_task` or `max_hops_per_request` enters `waiting_approval` with `action_kind = limit_reached` (extend `+N` turns, finalize current draft, or cancel).

### E. Adapter Protocol & Retry Policy
```python
@dataclass(frozen=True)
class AdapterCapabilities:
    streaming: bool = False
    supports_cancel: bool = True


class WorkerAdapter(Protocol):
    def capabilities(self) -> AdapterCapabilities: ...
    async def run_turn(
        self, packet: ContextPacket, cancel_event: asyncio.Event
    ) -> TurnResult: ...
```

| Error Class | Policy |
| :--- | :--- |
| `timeout`, `provider_error` | Retry up to 2 times (backoff `2s`, then `8s`), then pause the task with `last_error`. |
| `usage_limit` (HTTP 429) | No retry. Pause the task immediately (upstream router handles fallback). |
| `invalid_output` | 1 repair retry with validation error, then pause. |
| `cancelled` | Mark the turn cancelled; task follows human's cancel command. |

### F. Approval Gate & CLI
Gates are decided by `domain/policy.py` from action type and workspace config:
* **`finalize`** (default on): preview summary + proposed artifacts. Approve writes to `outputs/<task-id>/` and completes; reject-with-feedback queues a revision turn; cancel closes the task tree and pending approvals.
* **`handoff`** (optional): gates every `assign` / `transfer`.
* **`limit_reached`** (always on): see Section 6.D.

| Command | Description |
| :--- | :--- |
| `noirch check <workspace>` | Validate workspace schema, path confinement, and model IDs against router. |
| `noirch run <workspace> "<request>"` | Create channel + root task, run loop, prompt for approvals. |
| `noirch resume <workspace> <task-id>` | Re-queue a paused task or re-prompt pending approvals. |
| `noirch status <workspace> [task-id]` | Read-only task tree and statuses. |
| `noirch transcript <workspace> <channel-id>` | Read-only channel transcript. |
| `noirch cancel <workspace> <task-id>` | Cancel a task tree. |

---

## 7. Delivery Plan (Feature Branches)

0. **`main` initial commit:** `AGENTS.md`, `LICENSE`, `.gitignore`, `.env.example`, `pyproject.toml`, `uv.lock`, `README.md`, `docs/mvp-design.md`, package skeleton & passing smoke test, pushed to `raintyaa/noirch`.
1. **`feat/core-domain-and-sqlite`:** `domain/` (`models`, `output`, `routing`, `guards`, `policy`, `packets`) + `store/` + `runtime/recovery.py`, with unit tests and real-SQLite WAL tests for atomic claims, idempotency, and crash recovery.
2. **`feat/workspace-and-adapters`:** `config.py`, `workspace/loader.py` (confinement, 20k prompt cap, forbidden fields), `workspace/isolation.py`, `adapters/router_api.py` (retries, 429, redaction), `adapters/fake.py`, plus security/redaction tests.
3. **`feat/runtime-and-cli`:** `runtime/loop.py`, approval gate, `cli.py`, `examples/demo-workspace`, E2E tests with `FakeWorkerAdapter`, and a live smoke test through 9Router.

---

## 8. Pre-Specified Requirements for Deferred Features (v1.1+)

* **Local Server + `/ws/events`:** bind `127.0.0.1` only; require a random per-install bearer token on every HTTP and WebSocket request; strictly validate the WebSocket `Origin` header; approval endpoints require token + pending approval ID; stream tails `events` by `seq` with envelope `{ seq, event_id, type, channel_id, task_id, timestamp, payload }`.
* **`HeadlessCLIAdapter`:** gate the entire CLI turn before launch; configure CLI permissions restrictively and set `cwd` to the task isolation folder; never default to `full_access`; mark crashed CLI turns `interrupted` requiring explicit human resume (non-idempotent); kill the full process tree on Windows upon cancel/timeout.
* **`worktree` isolation:** one branch + worktree per coding task, cleaned up on completion or cancellation.
* **`auto_accept` / `full_access`:** opt-in per workspace, never default; `limit_reached` remains always on.

---

## 9. v1.0 Acceptance Criteria

* `noirch check examples/demo-workspace` passes, and unknown model IDs fail with a clear message.
* The 2-agent demo (`strategist` + `critic`) runs end-to-end via `noirch run` with both `FakeWorkerAdapter` and live router.
* The `finalize` gate works: approve writes artifacts to `outputs/<task-id>/` and completes; reject with feedback produces a revision turn by the owner.
* Reaching `max_turns_per_task` triggers `limit_reached` approval (never silent failure or endless loop).
* Killing the process mid-run and restarting leaves zero duplicate messages, marks `running` tasks `paused`, and `noirch resume` completes cleanly.
* Security tests pass: path traversal and forbidden workspace fields are rejected, and the API key never appears in SQLite, events, or logs.
* `uv run ruff check .`, `uv run ruff format --check .`, `uv run basedpyright`, and `uv run pytest` all pass cleanly.
