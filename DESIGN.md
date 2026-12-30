---
name: Noirch
description: Local multi-agent orchestrator and native coding/research desktop workbench in the Warm Graphite Studio design system.
colors:
  canvas-obsidian-stone: "#141411"
  panel-graphite: "#1b1a16"
  surface-warm-slate: "#22211c"
  surface-hover: "#2b2a24"
  surface-active: "#2e2c26"
  border-hairline: "#33312a"
  border-strong: "#4a473e"
  ink-alabaster: "#eceae2"
  ink-secondary: "#c2bcae"
  ink-muted-stone: "#9c988b"
  action-alabaster-hover: "#f5f3ec"
  amber-gate: "#d97706"
  amber-text: "#f0b15e"
  sage-live: "#4d9e6b"
  sage-text: "#7bc496"
  crimson-diff: "#dc2626"
  crimson-text: "#ef8a8a"
  info-slate-text: "#b8c2cf"
  avatar-gemini-bg: "#232925"
  avatar-claude-bg: "#2b201b"
  avatar-openai-bg: "#1e2721"
  avatar-deepseek-bg: "#1e232b"
  avatar-zai-bg: "#272028"
typography:
  title:
    fontFamily: "\"Segoe UI Variable Text\", \"Segoe UI\", \"Inter\", system-ui, -apple-system, sans-serif"
    fontSize: "20px"
    fontWeight: 600
    lineHeight: "1.25"
    letterSpacing: "-0.02em"
  body:
    fontFamily: "\"Segoe UI Variable Text\", \"Segoe UI\", \"Inter\", system-ui, -apple-system, sans-serif"
    fontSize: "13.5px"
    fontWeight: 400
    lineHeight: "1.5"
  label:
    fontFamily: "\"Segoe UI Variable Text\", \"Segoe UI\", \"Inter\", system-ui, -apple-system, sans-serif"
    fontSize: "11px"
    fontWeight: 600
    lineHeight: "1.3"
    letterSpacing: "0.04em"
  mono:
    fontFamily: "\"Cascadia Code\", \"JetBrains Mono\", \"Consolas\", ui-monospace, monospace"
    fontSize: "11.5px"
    fontWeight: 400
    lineHeight: "1.5"
rounded:
  xs: "5px"
  sm: "6px"
  md: "10px"
  lg: "12px"
  pill: "999px"
spacing:
  topbar: "38px"
  sidebar: "248px"
  inspector: "330px"
  thread-max: "720px"
components:
  button-primary:
    backgroundColor: "{colors.ink-alabaster}"
    textColor: "{colors.canvas-obsidian-stone}"
    rounded: "{rounded.sm}"
    padding: "0 11px"
    height: "30px"
  button-primary-hover:
    backgroundColor: "{colors.action-alabaster-hover}"
  button-secondary:
    backgroundColor: "{colors.surface-warm-slate}"
    textColor: "{colors.ink-alabaster}"
    rounded: "{rounded.sm}"
    padding: "0 11px"
    height: "30px"
  button-send:
    backgroundColor: "{colors.ink-alabaster}"
    textColor: "{colors.canvas-obsidian-stone}"
    rounded: "{rounded.sm}"
    padding: "0 12px"
    height: "28px"
  composer-card:
    backgroundColor: "{colors.surface-warm-slate}"
    textColor: "{colors.ink-alabaster}"
    rounded: "{rounded.lg}"
  approval-card:
    backgroundColor: "{colors.surface-warm-slate}"
    textColor: "{colors.ink-alabaster}"
    rounded: "{rounded.md}"
---

# Design System: Noirch

## Overview

**Creative North Star: "Warm Graphite Studio"**

Noirch is a calm, matte desktop workbench for supervising multi-agent AI work across software coding, university/academic research, writing, and daily operations. The visual system pairs the clean, rounded ergonomics of modern desktop agent tools (**Antigravity**, **Claude Desktop**, **ChatGPT Desktop**) with a warm matte graphite-stone material palette (`#141411` to `#22211c`) that steps away from generic cold black-and-blue AI interfaces.

Chrome recedes completely so three signals carry immediate clarity: **who is speaking** (circular model-aware provider avatars inside a borderless editorial group-chat thread), **what is changing** (clean unified diffs and collapsible tool traces), and **what needs a human decision** (warm-amber approval gates). Non-Git workspaces—such as college coursework or writing folders—automatically hide Git chrome so every domain feels native.

**Key Characteristics:**
- Warm matte graphite-stone layers separated by crisp `1px` hairlines (`#33312a`), zero neon glows.
- Monochrome warm alabaster (`#eceae2`) primary actions; chromatic hues reserved strictly for live state, diffs, approvals, and provider avatar emblems.
- Borderless editorial multi-agent thread with left-gutter circular model-provider avatars, `Handoff → @agent` dividers, and quoted reply references.
- Adaptive 3-pane desktop layout (`38px` top bar, collapsible `248px` sidebar, centered `720px` thread column, collapsible `330px` inspector).

## Colors

The palette follows a **Restrained** strategy built on warm graphite neutrals, high-contrast alabaster ink, and disciplined semantic tones.

### Primary
- **Warm Alabaster** (`#eceae2`): High-contrast primary actions (`Send`, `Approve`, `Create`), active tab underlines, brand mark fill, and primary text ink.
- **Soft Alabaster Hover** (`#f5f3ec`): Subtle hover lift on alabaster primary controls.

### Neutral
- **Canvas Obsidian Stone** (`#141411`): Primary workspace reading canvas, code viewers, diff backgrounds, and form input wells.
- **Panel Graphite** (`#1b1a16`): Slim `38px` top header, left project sidebar, right inspector drawer, and collapsed tool-trace cards.
- **Surface Warm Slate** (`#22211c`): Floating composer, human prompt bubbles, inline approval cards, inspector agent cards, and popovers.
- **Surface Hover** (`#2b2a24`) / **Surface Active** (`#2e2c26`): Subtle interactive feedback and active selection states.
- **Border Hairline** (`#33312a`) / **Border Strong** (`#4a473e`): Structural `1px` pane dividers, card outlines, focus-within borders, and modal frames.
- **Ink Secondary** (`#c2bcae`) / **Ink Muted Stone** (`#9c988b`): Agent body prose, metadata timestamps, labels, and placeholders (all tuned for WCAG AA readability).

### Semantic & Provider Identity
- **Drafting Amber** (`#d97706` / text `#f0b15e`): Reserved strictly for approval gates, pending run indicators, paused tasks, and modified Git file codes (`M`).
- **Sage Live** (`#4d9e6b` / text `#7bc496`): Reserved strictly for live WebSocket health, successful tool calls, and diff additions (`+`).
- **Muted Crimson** (`#dc2626` / text `#ef8a8a`): Reserved strictly for errors, destructive cancel actions, failed tool runs, and diff deletions (`-`).
- **Avatar Tints:** Desaturated mineral backgrounds for circular provider emblems (`#232925` Gemini, `#2b201b` Claude, `#1e2721` OpenAI/Codex, `#1e232b` DeepSeek, `#272028` Zai/GLM).

### Named Rules
**The Quiet Chrome Rule.** Structural surfaces stay strictly monochrome warm graphite; chromatic color appears only for state (`Live`, `Approval Required`, diffs), provider avatars, and urgent errors.

## Typography

**Body / UI Font:** `"Segoe UI Variable Text", "Segoe UI", "Inter", system-ui, -apple-system, sans-serif`
**Mono Font:** `"Cascadia Code", "JetBrains Mono", "Consolas", ui-monospace, monospace`

**Character:** One clean native UI sans carries headings, labels, navigation, buttons, and agent prose; monospace is reserved strictly for file paths, model route IDs, commands, keyboard hints, and unified diffs.

### Hierarchy
- **Title** (600, `20px`, `1.25`, `-0.02em`): Calm empty-state home heading (`Ready in <workspace>`).
- **Body** (400, `13.5px`, `1.5`): Transcript messages, approval summaries, and composer input. Agent prose uses `1.58` line-height capped at `68ch`.
- **Label** (600, `11px`, `0.04em`, uppercase): Sidebar group headings (`PINNED`, `PROJECTS`) and modal section labels.
- **Mono** (400, `11.5px`, `1.5`): Paths, model route IDs, diffs, and tool traces. All timestamps, counters, and byte sizes enforce `tabular-nums`.

### Named Rules
**The Right-Rail Timing Rule.** Relative timestamps (`now`, `2m`, `5h`, `2d`), file sizes, and task metrics align cleanly along the right edge with `font-variant-numeric: tabular-nums`.

## Layout

Noirch uses a full-viewport (`100vh`) locked desktop shell:
- **Top Chrome (`38px` frameless titlebar):** Tauri runs with `decorations: false` and `backgroundColor: #141411`, placing drag/double-click-maximize, the 3-piece diagonal-cut geometric `N` mark + `Noirch`, sidebar toggle (`Ctrl+B`), single active breadcrumb (`workspace / channel`), quiet `Live` indicator, inspector toggle (`Ctrl+I`), studio gear icon, and native Minimize/Maximize/Close controls inside one unified 38px bar (`F11` toggles borderless fullscreen).
- **Left Sidebar (`248px`, collapsible):** Hairline `+ New Run`, live search (`Ctrl+K`), `Pinned`, `Projects` (expanded active workspace with human-readable channel titles + clickable recent workspaces), and anchored `Agent Studio · Models` footer.
- **Center Stage (`minmax(0, 1fr)`):** Centered readable thread column (`max-width: 720px`) with Group Roster Strip, editorial turns, inline approval cards, and a bottom-anchored 2-tier floating composer (`max-width: 720px`).
- **Right Inspector (`330px`, collapsible):** Segmented tabs adapting automatically to repo type (`Tasks | Files | Git | Artifacts | Agents` for Git repositories; `Tasks | Files | Artifacts | Agents` for non-Git folders), defaulting to `Agents` (+ `Git Changes` summary when Git is present).
- **Responsive (`<=1024px`):** Sidebars collapse cleanly into `position: absolute` overlay drawers so the center thread and composer stay unobstructed.

## Elevation & Depth

Surfaces are **flat tonal layers** at rest separated by `1px` hairlines (`#33312a`). Ambient shadows appear strictly on floating layers that sit above the canvas:
- **Composer Elevation** (`0 6px 20px rgba(0, 0, 0, 0.28)`): Anchors the 2-tier input gently above the `#141411` thread.
- **Popover / Overlay Elevation** (`0 12px 28px rgba(0, 0, 0, 0.42)`): Separates custom `ModelPicker` popovers, `Policy` popovers, connection dialog, modals, and `<1024px` overlay drawers.

### Named Rules
**The Flat-By-Default Rule.** Rest-state cards, sidebars, and tool accordions never use drop shadows or glow halos; depth comes from `#141411` → `#1b1a16` → `#22211c` tonal shifts and `1px` borders.

## Shapes

Smooth, disciplined corners tuned for long daily work sessions:
- **Micro controls & inputs (`5px`–`6px`):** Buttons, tool traces, search bar, mention chips, and model trigger.
- **Cards & modals (`10px`):** Approval gate card, human prompt bubble, inspector agent cards, and popovers.
- **Floating composer & main dialogs (`12px`):** Outer composer container, `WorkspaceModal`, and `StudioModal`.
- **Circular identity (`999px`):** Model-provider `AgentAvatar` emblems, status dots, and compact status badges.

## Components

### Buttons
- **Shape:** Refined compact radius (`6px`), crisp `1px` stroke.
- **Primary (`btn-alabaster` / `btn-primary` / `btn-send`):** Warm alabaster `#eceae2` fill with `#141411` ink; used for `Send`, `Approve`, `Create`, and `Resume`.
- **Secondary (`btn`):** Warm slate `#22211c` fill with `#33312a` border; lifts to `#2b2a24` / `#4a473e` on hover.
- **Danger (`btn-danger` / `btn-ghost-danger`):** Muted crimson tint strictly for destructive cancel/delete actions.

### AgentAvatar (Signature Component)
- **Style:** Circular provider-aware emblem (`22px` roster, `26px` inspector, `30px` thread gutter) with desaturated mineral background and crisp authored inline SVG glyph (`gemini` gold-teal 4-point star, `claude` terracotta starburst, `openai` sage knot, `deepseek` slate wave, `zai` plum prism, or initial monogram fallback).
- **Group Roster Strip:** Overlapping `-6px` stack above every thread, showing active agents at a glance and clicking straight to the `Agents` inspector tab.

### Inline Approval Gate Card
- **Style:** Warm slate (`#22211c`) surface with `1px` amber-tinted border (`rgba(217, 119, 6, 0.42)`), amber-tinted header strip, live amber status dot, target file path or `$ command` preview, unified `DiffViewer`, and inline `Approve` + `Reject` + revision feedback input.

### Unified 2-Tier Composer
- **Style:** Floating `#22211c` card (`12px` radius) with three quiet bands: top context strip (project picker, conditional Git branch chip, `@agent` route chips), borderless auto-growing `<textarea>` (`resize: none`), and bottom utility bar (custom searchable `ModelPicker` popover, refresh, interactive `Policy` chip, and alabaster `Send`).

### Custom ModelPicker Popover
- **Style:** Replaces clipped native `<select>` controls in compact surfaces with a truncated trigger button + full-width floating popover (`min-width: 270px`) featuring live search, provider color dots, and full untruncated 9Router model route IDs.

### Navigation & Inspector
- **Style:** Hairline project tree with `Pinned` favorites (`localStorage`), right-aligned relative timestamps, underline-indicated segmented inspector tabs, and clean `Git Changes` summary.

## Do's and Don'ts

### Do:
- **Do** keep structural chrome monochrome warm graphite (`#141411` / `#1b1a16` / `#22211c`) and reserve `#d97706`, `#4d9e6b`, and `#dc2626` strictly for state and diffs.
- **Do** display clean Windows paths (strip `\\?\`) and human-readable channel titles everywhere.
- **Do** hide Git branch chips, the `Git` tab, and `Git Changes` automatically when `is_git_repo` is false.
- **Do** use custom popovers for compact pickers so model IDs never clip inside scroll containers.
- **Do** theme browser defaults (`::selection`, `caret-color`, scrollbars, `:focus-visible`, `tabular-nums`).

### Don't:
- **Don't** reintroduce cold blue-black backgrounds (`#0c0e12`), Tailwind sky-blue translucent pills (`#60a5fa`), or gradient brand badges.
- **Don't** add zero-offset glow halos around status dots or thick colored `border-left` stripes on callout cards.
- **Don't** duplicate workspace identity across both top bar pills and sidebar buttons.
- **Don't** render fake or unbacked controls (no placeholder voice buttons, cloud sync badges, or fake IDE buttons).
- **Don't** leave raw browser textarea resize handles visible on the composer.
