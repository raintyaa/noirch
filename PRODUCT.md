# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Solo builders, students, and technical operators running multi-model local AI workflows through 9Router across balanced daily tracks: software coding, university/academic coursework (`kuliah`, laporan, riset), content/script research, and daily operational automation.

## Product Purpose

Noirch is a lightweight, clean-room MIT local multi-agent orchestrator and native coding/tool harness that coordinates multiple AI agents—each configurable to different models via local 9Router—inside a single supervised thread with deterministic human approval gates, real workspace file/git/shell tools, and crash-safe SQLite persistence. Success means the user can launch, steer, inspect, and safely approve real multi-agent work across coding, writing/research, and ops projects from one fast desktop workbench.

## Positioning

Unlike cloud-hosted single-model chat clients or opaque autonomous CLIs, Noirch combines multi-agent collaboration (explicit `@agent` routing, structured handoffs, and per-task or per-agent model choice across local 9Router providers) with orchestrator-enforced approval gates (unified file diffs and shell command previews before execution) in a local-first Tauri desktop workbench.

## Operating Context

- Local Windows desktop `.exe` (Tauri 2 shell wrapping an authenticated loopback `noirch serve` backend on `127.0.0.1` and local 9Router on `127.0.0.1:20128/v1`).
- Multi-project folders on disk configured via `workspace.yaml` or `.noirch/workspace.yaml`, with local Git repositories and per-workspace SQLite WAL state (`.noirch/state.db`).
- Balanced daily switching between code implementation, university/academic coursework (reports, literature summaries, presentations), research/script drafting, and operational tasks.
- Non-Git folders (such as college courses or writing workspaces) remain uncluttered by hiding Git-specific chrome when no repository is detected.
- Four equally critical daily moments:
  1. Reviewing unified diffs, shell commands, and approve/reject decisions at approval gates.
  2. Following multi-agent conversations and handoffs clearly (who speaks, which model ran, which task owns the turn).
  3. Navigating projects/folders, workspace files, and git status like an IDE.
  4. Switching agents and models inline without opening nested modals.

## Capabilities and Constraints

- **Confirmed v1.2 backend capabilities:**
  - Recent workspaces list, inspect/open/init workspace (`coding` and `general` templates, `hidden` or `root` layout), and native folder picker.
  - Channels, tasks, messages, approvals, artifacts, and real-time WebSocket event stream (`workspace_switched` resets state cleanly).
  - Live 9Router model catalog (`/api/models`), per-task `model_override`, and Agent Studio CRUD (`workspace.yaml` + prompt files).
  - 10 path-jailed workspace tools (`list_dir`, `read_file`, `find_files`, `grep_search`, `git_status`, `git_diff`, `write_file`, `edit_file`, `delete_file`, `run_command`) with configurable `auto` / `ask` / `deny` policies per tool class (`read_only`, `file_write`, `shell_exec`), `max_tool_steps_per_turn`, and `command_timeout_seconds`.
  - Workspace files browser, file reader, git status/diff endpoint, and per-channel event log.
- **Security & architectural invariants:**
  - `src/noirch/domain/` stays pure zero-I/O Python.
  - SQLite WAL discipline (`BEGIN IMMEDIATE`, no blocking I/O inside transactions).
  - Loopback-only control plane (`127.0.0.1`/`localhost`) with Bearer token authentication and strict Origin allowlist.
  - No secrets persisted or logged in UI, DB, transcripts, or errors (`NOIRCH_ROUTER_API_KEY`, `NOIRCH_SERVER_TOKEN`).
  - Deterministic orchestrator-enforced approval gates (never left to agent discretion).
  - Every visible UI affordance must map to a real Noirch capability (no fake cloud sync, no fake voice dictation, no unbacked IDE launchers).
- **Known UI/UX gaps in v1.2 to resolve in v1.3:**
  - Windows verbatim UNC prefix (`\\?\`) leaked into displayed workspace path.
  - Channels currently show raw IDs without human-readable titles/previews.
  - Workspace metadata does not yet expose lightweight active `git_branch` for the composer context strip.

## Brand Commitments

- **Name:** Noirch (clean-room MIT).
- **Locked merged visual direction — `Warm Graphite Studio`:**
  - Clean, rounded desktop-native ergonomics inspired by **Antigravity**, **ChatGPT Desktop**, and **Claude Desktop** (Opsi 1 structure & calm reading measure, 8–12px corners, zero crosshair clutter or generic dark-blue translucent AI-slop pills).
  - Distinctive warm matte graphite-stone palette from Opsi 2 (`#141411` canvas, `#1B1A16` sidebars/drawer, `#22211C` cards/composer, `#33312A` 1px borders, `#ECEAE2` warm alabaster text, `#9C988B` muted stone, `#D97706` drafting amber approval gates, `#4D9E6B` sage green live/additions, `#DC2626` muted crimson deletions).
  - **Signature differentiator — Multi-Agent Group-Chat Presence with Model-Aware Provider Avatars:** Agents communicate inside a calm group-chat room where every agent displays a crisp circular emblem avatar derived from its configured model provider (Gemini star, Claude starburst, OpenAI/Codex knot, DeepSeek wave, Zai/GLM prism, or initial monogram fallback), supported by a Group Roster Strip and quoted reply/handoff lines (`↳ replying to @agent` / `Handoff → @agent`).
- **Workflow commitment:** User selected **comp-first** UI construction (approve visual comps before writing frontend redesign code).

## Evidence on Hand

- Working desktop executable: `desktop/src-tauri/target/release/noirch.exe` connected live to loopback `noirch serve` and 9Router (`ag/gemini-4-neon-high`, `ag/claude-sonnet-5-5`, `openai-codex`, `opencode-free`, `deepseek`, `zai`).
- Verified test baseline: 144 passing Python tests, 10 passing desktop tests, 6 passing Rust Tauri tests.
- Incumbent v1.2 desktop screenshot serves strictly as anti-reference evidence of what must be replaced.
- Reference desktop screenshot provided by user (Antigravity desktop shell) as an ergonomics and calm-chrome benchmark.
- No fabricated testimonials, user counts, pricing, cloud features, or benchmark claims.

## Product Principles

1. **Quiet tool, loud signal:** The workbench chrome recedes so diffs, agent handoffs, and approval gates immediately command attention.
2. **Earned familiarity over novelty:** Use disciplined desktop-native navigation, composer, and drawer patterns at the craft bar of Antigravity, Claude Desktop, and ChatGPT Desktop.
3. **Inline control before modals:** Keep project, branch, agent route, model override, and tool policy one click away from the composer.
4. **Honest multi-domain utility:** Feel equally composed for code diffs, research/script drafts, and operational checklists—not strictly a terminal skin or chat toy.
5. **Truthful affordances only:** Never render decorative or unbacked controls; every button, chip, and badge reflects live orchestrator state.
