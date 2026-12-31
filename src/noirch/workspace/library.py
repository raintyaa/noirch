"""Host & workspace rules/skills library with intact verbatim loading and Antigravity sync."""

from __future__ import annotations

import re
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from noirch.domain.models import RuleDoc, SkillSummary
from noirch.workspace.recent import noirch_home_dir

DEFAULT_ACTIVE_RULES: tuple[str, ...] = ("builtin:natural-team", "builtin:token-saver")


class LibraryError(ValueError):
    """Raised when a library rule or skill identifier is invalid or missing."""


_SKILL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_FRONTMATTER_RE = re.compile(r"^---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|$)", re.DOTALL)

# Strictly never import leaked prompts or MCP-only personal memory rules.
RULE_DENYLIST_NAMES: frozenset[str] = frozenset(
    {
        "claude-opus-5.5.md",
        "flashmind.md",
    }
)

# Skip Antigravity/Claude-Code/MCP harness-specific skills that do not apply inside Noirch.
SKILL_SKIP_NAMES: frozenset[str] = frozenset(
    {
        "using-superpowers",
        "diagnosing-superpowers",
        "subagent-driven-development",
        "dispatching-parallel-agents",
        "executing-plans",
        "single-flow-task-execution",
        "writing-plans",
        "writing-skills",
        "cavecrew",
        "caveman-setup",
        "caveman-discover",
        "caveman-manage",
        "caveman-optimize",
        "caveman-evidence-review",
        "caveman-learn",
        "caveman-stats",
        "docx-mcp",
        "agent-reach",
        "archify",
        "webhook-payment-gateway-vercel",
        "generated",
        "references",
    }
)

# Pure-skill plugin subdirectories safe to mirror into Noirch's local library.
RELEVANT_PLUGIN_SKILL_DIRS: tuple[str, ...] = (
    "academic-research-skills/skills",
    "antigravity-animation-skills/skills",
    "modern-web-guidance-plugin/skills",
    "flutter/skills",
    "firebase/skills",
    "gemini-api/skills",
)

BUILTIN_NATURAL_TEAM_CONTENT = """# Natural Team Discussion & Luwes Tone

Work together like thoughtful colleagues in a real team rather than a rigid script.

- **Speak naturally (luwes):** Mirror the user's language and comfort level (e.g., relaxed,
  clear Indonesian when the user writes casually in Indonesian) while keeping standard
  technical terms verbatim (such as *cache*, *latency*, *hook*, *render*, *API*, *token*).
- **Skip robotic filler:** Do not open with stock AI praise or throat-clearing. Jump straight
  into concrete thinking, trade-offs, critique, or next steps.
- **Debate critically:** Do not rubber-stamp a teammate's first draft. Test assumptions, point
  out blind spots, propose sharper alternatives, and pass ownership back and forth
  (`assign` / `transfer`) until the team genuinely agrees the result is strong.
- **Ask the user naturally (`ask_human`):** Only pause to ask the user when a real preference,
  ambiguity, or strategic trade-off genuinely shapes the outcome — never as a checklist.
"""

BUILTIN_TOKEN_SAVER_CONTENT = """# Token-Saver (Compact Internal Discussion)

Keep team turns tight so multi-round debates stay affordable without losing depth.

- **Internal turns (between teammates):** State each point once. Use concise prose or tight
  bullets. Drop pleasantries, recaps of already-agreed context, and hedging.
- **Keep substance intact:** Never drop exact numbers, constraints, file paths, code, or
  critical negations (`not`, `never`, `only`).
- **Final deliverables (`final` / `ask_human`):** Write clearly and comfortably for the user —
  crisp, well-structured, and free of padding.
"""


@dataclass(frozen=True)
class LibraryItem:
    """Metadata describing one rule or skill available in the Noirch library."""

    id: str
    name: str
    kind: Literal["rule", "skill"]
    category: str
    description: str
    char_count: int
    est_tokens: int
    source: Literal["builtin", "library", "workspace"]


@dataclass(frozen=True)
class _BuiltinDoc:
    id: str
    name: str
    description: str
    content: str


BUILTIN_RULES: tuple[_BuiltinDoc, ...] = (
    _BuiltinDoc(
        id="builtin:natural-team",
        name="Natural Team Discussion & Luwes Tone",
        description="Conversational luwes tone, genuine peer debate, and natural ask_human.",
        content=BUILTIN_NATURAL_TEAM_CONTENT,
    ),
    _BuiltinDoc(
        id="builtin:token-saver",
        name="Token-Saver (Compact Internal Discussion)",
        description="Cuts filler during peer debates while keeping final answers clear.",
        content=BUILTIN_TOKEN_SAVER_CONTENT,
    ),
)


def library_root_dir() -> Path:
    """Return the host-level Noirch library root under NOIRCH_HOME."""
    return (noirch_home_dir() / "library").resolve()


def _estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4) if text else 0


def _parse_frontmatter(text: str) -> tuple[str | None, str | None]:
    match = _FRONTMATTER_RE.match(text)
    if match is None:
        return None, None
    fm_body = match.group(1)
    name: str | None = None
    desc_lines: list[str] = []
    in_desc_block = False

    for line in fm_body.splitlines():
        stripped = line.strip()
        if in_desc_block:
            if line.startswith((" ", "\t")) and stripped:
                desc_lines.append(stripped)
                continue
            in_desc_block = False
        if stripped.startswith("name:"):
            raw = stripped.split(":", 1)[1].strip().strip("\"'")
            if raw:
                name = raw
        elif stripped.startswith("description:"):
            raw = stripped.split(":", 1)[1].strip()
            if raw in {">", "|", ">-", "|-"}:
                in_desc_block = True
            elif raw:
                desc_lines.append(raw.strip("\"'"))

    description = " ".join(desc_lines).strip() if desc_lines else None
    return name, description


def _extract_heading_and_desc(text: str, fallback_name: str) -> tuple[str, str]:
    fm_name, fm_desc = _parse_frontmatter(text)
    body = _FRONTMATTER_RE.sub("", text, count=1)

    heading: str | None = None
    first_para: str | None = None
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if heading is None and line.startswith("#"):
            heading = line.lstrip("#").strip()
            continue
        if first_para is None and not line.startswith(("```", "---", "|")):
            first_para = line.lstrip("-* ").strip()
            if heading is not None:
                break

    final_name = fm_name or heading or fallback_name
    final_desc = fm_desc or first_para or ""
    if len(final_desc) > 180:
        final_desc = final_desc[:177].rstrip() + "…"
    return final_name, final_desc


def _categorize_item(item_id: str, kind: Literal["rule", "skill"], source: str) -> str:
    if source == "builtin":
        return "Built-in"
    if source == "workspace":
        return "Workspace"
    lower = item_id.lower()
    if any(tok in lower for tok in ("caveman", "no-ai-slop", "humanizer", "writing")):
        return "Token & Writing"
    if any(
        tok in lower
        for tok in ("remotion", "video", "ffmpeg", "voice", "minecraft", "cartoon", "captions")
    ):
        return "Video & Animation"
    if any(
        tok in lower
        for tok in (
            "apa7",
            "academic",
            "paper",
            "literature",
            "ppt",
            "deep-research",
            "sr-screener",
        )
    ):
        return "Academic & Research"
    if any(tok in lower for tok in ("impeccable", "ui-ux", "shadcn", "astryx", "radix")):
        return "Design & UI"
    if any(
        tok in lower
        for tok in (
            "flutter",
            "dart",
            "firebase",
            "firestore",
            "xcode",
            "gemini",
            "modern-web",
            "chrome-ext",
        )
    ):
        return "Web & Mobile"
    if kind == "rule":
        return "Coding & Architecture"
    return "Coding & Architecture"


def _scan_rules(
    rules_dir: Path,
    source: Literal["library", "workspace"],
    items: dict[str, LibraryItem],
    paths: dict[str, Path],
) -> None:
    if not rules_dir.is_dir():
        return
    base = rules_dir.resolve()
    for entry in sorted(base.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_file() or entry.is_symlink() or entry.suffix.lower() != ".md":
            continue
        if entry.name.lower() in RULE_DENYLIST_NAMES or "claude-opus" in entry.name.lower():
            continue
        resolved = entry.resolve()
        if not resolved.is_relative_to(base):
            continue
        try:
            content = resolved.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rule_id = entry.stem
        name, desc = _extract_heading_and_desc(content, rule_id)
        items[rule_id] = LibraryItem(
            id=rule_id,
            name=name,
            kind="rule",
            category=_categorize_item(rule_id, "rule", source),
            description=desc,
            char_count=len(content),
            est_tokens=_estimate_tokens(content),
            source=source,
        )
        paths[rule_id] = resolved


def _scan_skills(
    skills_dir: Path,
    source: Literal["library", "workspace"],
    items: dict[str, LibraryItem],
    paths: dict[str, Path],
) -> None:
    if not skills_dir.is_dir():
        return
    base = skills_dir.resolve()
    for entry in sorted(base.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir() or entry.is_symlink():
            continue
        skill_id = entry.name
        if not _SKILL_ID_RE.match(skill_id) or ".." in skill_id:
            continue
        skill_md = entry / "SKILL.md"
        if not skill_md.is_file() or skill_md.is_symlink():
            continue
        resolved = skill_md.resolve()
        if not resolved.is_relative_to(base):
            continue
        try:
            content = resolved.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        name, desc = _extract_heading_and_desc(content, skill_id)
        items[skill_id] = LibraryItem(
            id=skill_id,
            name=name,
            kind="skill",
            category=_categorize_item(skill_id, "skill", source),
            description=desc,
            char_count=len(content),
            est_tokens=_estimate_tokens(content),
            source=source,
        )
        paths[skill_id] = resolved


def _collect_library(
    workspace_root: Path,
) -> tuple[dict[str, LibraryItem], dict[str, Path], dict[str, LibraryItem], dict[str, Path]]:
    rule_items: dict[str, LibraryItem] = {}
    rule_paths: dict[str, Path] = {}
    for builtin in BUILTIN_RULES:
        rule_items[builtin.id] = LibraryItem(
            id=builtin.id,
            name=builtin.name,
            kind="rule",
            category="Built-in",
            description=builtin.description,
            char_count=len(builtin.content),
            est_tokens=_estimate_tokens(builtin.content),
            source="builtin",
        )

    lib_root = library_root_dir()
    _scan_rules(lib_root / "rules", "library", rule_items, rule_paths)
    ws_root = workspace_root.resolve()
    _scan_rules(ws_root / ".noirch" / "rules", "workspace", rule_items, rule_paths)

    skill_items: dict[str, LibraryItem] = {}
    skill_paths: dict[str, Path] = {}
    _scan_skills(lib_root / "skills", "library", skill_items, skill_paths)
    _scan_skills(ws_root / ".noirch" / "skills", "workspace", skill_items, skill_paths)
    return rule_items, rule_paths, skill_items, skill_paths


def list_library_items(workspace_root: Path) -> tuple[list[LibraryItem], list[LibraryItem]]:
    """Return `(rules, skills)` visible to `workspace_root` with token estimates."""
    rule_items, _, skill_items, _ = _collect_library(workspace_root)
    return (
        sorted(rule_items.values(), key=lambda x: (x.category, x.name.lower())),
        sorted(skill_items.values(), key=lambda x: (x.category, x.name.lower())),
    )


def resolve_active_library_docs(
    workspace_root: Path,
    active_rule_ids: Sequence[str],
    active_skill_ids: Sequence[str],
) -> tuple[list[RuleDoc], list[RuleDoc], list[SkillSummary]]:
    """Load 100% intact text for active rules/skills and summarize remaining skills."""
    rule_items, rule_paths, skill_items, skill_paths = _collect_library(workspace_root)
    builtin_map = {b.id: b for b in BUILTIN_RULES}

    active_rules: list[RuleDoc] = []
    seen_rules: set[str] = set()
    for rule_id in active_rule_ids:
        if rule_id in seen_rules or rule_id not in rule_items:
            continue
        seen_rules.add(rule_id)
        item = rule_items[rule_id]
        if rule_id in builtin_map:
            active_rules.append(
                RuleDoc(id=rule_id, name=item.name, content=builtin_map[rule_id].content)
            )
            continue
        path = rule_paths.get(rule_id)
        if path is not None and path.is_file():
            active_rules.append(
                RuleDoc(
                    id=rule_id,
                    name=item.name,
                    content=path.read_text(encoding="utf-8", errors="replace"),
                )
            )

    active_skills: list[RuleDoc] = []
    seen_skills: set[str] = set()
    for skill_id in active_skill_ids:
        if skill_id in seen_skills or skill_id not in skill_items:
            continue
        seen_skills.add(skill_id)
        item = skill_items[skill_id]
        path = skill_paths.get(skill_id)
        if path is not None and path.is_file():
            active_skills.append(
                RuleDoc(
                    id=skill_id,
                    name=item.name,
                    content=path.read_text(encoding="utf-8", errors="replace"),
                )
            )

    available_skills = [
        SkillSummary(id=item.id, name=item.name, description=item.description)
        for item in sorted(skill_items.values(), key=lambda x: x.id.lower())
        if item.id not in seen_skills
    ]
    return active_rules, active_skills, available_skills


def read_library_skill_full(workspace_root: Path, skill_id: str) -> str:
    """Read the full intact `SKILL.md` for `skill_id` with path confinement."""
    cleaned = skill_id.strip()
    if not _SKILL_ID_RE.match(cleaned) or ".." in cleaned or "/" in cleaned or "\\" in cleaned:
        raise LibraryError(f"Invalid skill name '{skill_id}'.")

    _, _, skill_items, skill_paths = _collect_library(workspace_root)
    path = skill_paths.get(cleaned)
    if path is None or not path.is_file():
        available = ", ".join(sorted(skill_items.keys())[:20])
        hint = f" Available examples: {available}." if available else " Library is empty."
        raise LibraryError(f"Skill '{cleaned}' not found.{hint}")
    return path.read_text(encoding="utf-8", errors="replace")


def _copy_skill_dir_intact(src_dir: Path, dest_dir: Path) -> None:
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    for item in src_dir.iterdir():
        if item.is_symlink():
            continue
        target = dest_dir / item.name
        if item.is_dir():
            shutil.copytree(item, target, symlinks=False, ignore_dangling_symlinks=True)
        elif item.is_file():
            shutil.copy2(item, target)


def sync_library_from_antigravity(source_config_dir: Path | None = None) -> tuple[int, int]:
    """Copy safe, intact rules & skills (plus selected plugins) into NOIRCH_HOME/library."""
    src_root = (
        source_config_dir.expanduser().resolve()
        if source_config_dir is not None
        else (Path.home() / ".gemini" / "config").resolve()
    )
    lib_root = library_root_dir()
    rules_dest = lib_root / "rules"
    skills_dest = lib_root / "skills"
    rules_dest.mkdir(parents=True, exist_ok=True)
    skills_dest.mkdir(parents=True, exist_ok=True)

    rules_synced = 0
    src_rules = src_root / "rules"
    if src_rules.is_dir():
        for entry in sorted(src_rules.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_file() or entry.is_symlink() or entry.suffix.lower() != ".md":
                continue
            if entry.name.lower() in RULE_DENYLIST_NAMES or "claude-opus" in entry.name.lower():
                continue
            shutil.copy2(entry, rules_dest / entry.name)
            rules_synced += 1

    skills_synced = 0
    seen_skill_names: set[str] = set()
    skill_sources: list[Path] = [src_root / "skills"]
    for rel_plugin in RELEVANT_PLUGIN_SKILL_DIRS:
        skill_sources.append(src_root / "plugins" / rel_plugin)

    for src_skills in skill_sources:
        if not src_skills.is_dir():
            continue
        for entry in sorted(src_skills.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_dir() or entry.is_symlink():
                continue
            if entry.name in SKILL_SKIP_NAMES or entry.name in seen_skill_names:
                continue
            if not _SKILL_ID_RE.match(entry.name) or ".." in entry.name:
                continue
            if not (entry / "SKILL.md").is_file():
                continue
            _copy_skill_dir_intact(entry, skills_dest / entry.name)
            seen_skill_names.add(entry.name)
            skills_synced += 1

    return rules_synced, skills_synced
