"""Strict Pydantic v2 schema and parser for structured agent JSON output."""

from __future__ import annotations

import json
import re
from typing import cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from noirch.domain.models import AgentAction

_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\r?\n(.*?)\r?\n```\s*$", re.DOTALL | re.IGNORECASE)
_CONTROL_BLOCK_RE = re.compile(
    r"```noirch-control\s*\r?\n(.*?)\r?\n```[ \t]*",
    re.DOTALL | re.IGNORECASE,
)

KNOWN_TOOL_NAMES: frozenset[str] = frozenset(
    {
        "list_dir",
        "read_file",
        "find_files",
        "grep_search",
        "git_status",
        "git_diff",
        "read_skill",
        "view_image",
        "write_file",
        "edit_file",
        "delete_file",
        "run_command",
    }
)
MAX_TOOL_CALLS_PER_STEP = 8


class AgentOutputError(ValueError):
    """Raised when raw agent output cannot be parsed or fails contract checks."""

    def __init__(self, detail: str, *, raw_text: str) -> None:
        super().__init__(detail)
        self.detail: str = detail
        self.raw_text: str = raw_text


class ArtifactOutput(BaseModel):
    """A proposed artifact file returned inside a `final` agent directive."""

    model_config = ConfigDict(extra="forbid")

    name: str
    content: str

    @field_validator("name")
    @classmethod
    def validate_plain_filename(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("Artifact name must not be empty.")
        if value != value.strip():
            raise ValueError("Artifact name must not have leading or trailing whitespace.")
        if "/" in value or "\\" in value:
            raise ValueError("Artifact name must be a plain filename without path separators.")
        if value in {".", ".."} or ".." in value:
            raise ValueError("Artifact name must not contain path traversal segments ('..').")
        if ":" in value:
            raise ValueError("Artifact name must not contain ':'.")
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
            raise ValueError("Artifact name must not contain control characters.")
        return value


class ToolCallOutput(BaseModel):
    """A structured tool invocation requested inside an `action: "tool"` turn."""

    model_config = ConfigDict(extra="forbid")

    tool: str
    args: dict[str, object] = Field(default_factory=dict)

    @field_validator("tool")
    @classmethod
    def validate_known_tool(cls, value: str) -> str:
        cleaned = value.strip()
        if cleaned not in KNOWN_TOOL_NAMES:
            allowed = ", ".join(sorted(KNOWN_TOOL_NAMES))
            raise ValueError(f"Unknown tool '{value}'. Allowed tools: {allowed}.")
        return cleaned


class AgentOutput(BaseModel):
    """Strict JSON contract required from every agent turn."""

    model_config = ConfigDict(extra="forbid")

    reply: str
    action: AgentAction
    target: str | None = None
    artifacts: list[ArtifactOutput] = Field(default_factory=list)
    tool_calls: list[ToolCallOutput] = Field(default_factory=list)

    @field_validator("reply")
    @classmethod
    def validate_non_empty_reply(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("'reply' must not be empty or whitespace-only.")
        return value

    @field_validator("target")
    @classmethod
    def validate_target_text(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("'target' must not be empty when provided.")
        return value

    @model_validator(mode="after")
    def validate_action_fields(self) -> AgentOutput:
        if self.action is AgentAction.TOOL:
            if not self.tool_calls:
                raise ValueError("'tool_calls' must contain at least 1 call when action is 'tool'.")
            if len(self.tool_calls) > MAX_TOOL_CALLS_PER_STEP:
                raise ValueError(
                    f"'tool_calls' must not exceed {MAX_TOOL_CALLS_PER_STEP} calls per step."
                )
            if self.target is not None:
                raise ValueError("'target' must be null/omitted when action is 'tool'.")
            if self.artifacts:
                raise ValueError("'artifacts' must be empty when action is 'tool'.")
            return self

        if self.tool_calls:
            raise ValueError("'tool_calls' must be empty unless action is 'tool'.")

        if self.action in {AgentAction.ASSIGN, AgentAction.TRANSFER}:
            if self.target is None:
                raise ValueError(f"'target' is required when action is '{self.action.value}'.")
            if self.artifacts:
                raise ValueError(f"'artifacts' must be empty when action is '{self.action.value}'.")
        elif self.action is AgentAction.ASK_HUMAN:
            if self.target is not None:
                raise ValueError("'target' must be null/omitted when action is 'ask_human'.")
            if self.artifacts:
                raise ValueError("'artifacts' must be empty when action is 'ask_human'.")
        elif self.action is AgentAction.FINAL and self.target is not None:
            raise ValueError("'target' must be null/omitted when action is 'final'.")
        return self


def _extract_json_text(raw_text: str) -> str:
    match = _CODE_FENCE_RE.match(raw_text)
    if match is not None:
        return match.group(1).strip()
    return raw_text.strip()


def _format_validation_error(exc: ValidationError) -> str:
    parts: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(item) for item in err["loc"])
        msg = err["msg"]
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts)


def parse_agent_output(
    raw_text: str,
    *,
    sender_id: str,
    valid_agent_ids: set[str],
) -> AgentOutput:
    """Parse either free-form Markdown + trailing `noirch-control` block or legacy JSON."""
    control_matches = list(_CONTROL_BLOCK_RE.finditer(raw_text))
    if control_matches:
        match = control_matches[-1]
        markdown_body = (raw_text[: match.start()] + raw_text[match.end() :]).strip()
        control_json = match.group(1).strip()
        try:
            parsed_obj: object = json.loads(control_json)
        except json.JSONDecodeError as exc:
            raise AgentOutputError(
                f"Invalid JSON in noirch-control block ({exc.msg} at line {exc.lineno} "
                f"column {exc.colno}).",
                raw_text=raw_text,
            ) from exc

        if not isinstance(parsed_obj, dict):
            raise AgentOutputError(
                "Expected a single JSON object inside the ```noirch-control``` block.",
                raw_text=raw_text,
            )

        payload = dict(cast(dict[str, object], parsed_obj))
        raw_reply = payload.get("reply")
        if markdown_body:
            if not isinstance(raw_reply, str) or not raw_reply.strip():
                payload["reply"] = markdown_body
            else:
                # Prefer the full free-form Markdown body so prose is never clipped by a short note.
                payload["reply"] = markdown_body
    else:
        candidate = _extract_json_text(raw_text)
        try:
            parsed_obj = json.loads(candidate)
        except json.JSONDecodeError as exc:
            raise AgentOutputError(
                f"Invalid JSON ({exc.msg} at line {exc.lineno} column {exc.colno}).",
                raw_text=raw_text,
            ) from exc

        if not isinstance(parsed_obj, dict):
            raise AgentOutputError(
                "Expected a single JSON object matching {reply, action, target, artifacts}.",
                raw_text=raw_text,
            )

        payload = cast(dict[str, object], parsed_obj)
    try:
        output = AgentOutput.model_validate(payload)
    except ValidationError as exc:
        raise AgentOutputError(
            f"Schema validation failed: {_format_validation_error(exc)}",
            raw_text=raw_text,
        ) from exc

    if output.target is not None:
        if output.target == sender_id:
            raise AgentOutputError(
                f"Invalid target '{output.target}': an agent cannot target itself.",
                raw_text=raw_text,
            )
        if output.target not in valid_agent_ids:
            allowed = ", ".join(sorted(valid_agent_ids))
            raise AgentOutputError(
                f"Unknown target '{output.target}'. Valid agent IDs: {allowed}.",
                raw_text=raw_text,
            )

    return output
