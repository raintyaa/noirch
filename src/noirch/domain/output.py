"""Strict Pydantic v2 schema and parser for structured agent JSON output."""

from __future__ import annotations

import json
import re
from typing import cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from noirch.domain.models import AgentAction

_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*\r?\n(.*?)\r?\n```\s*$", re.DOTALL | re.IGNORECASE)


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


class AgentOutput(BaseModel):
    """Strict JSON contract required from every agent turn."""

    model_config = ConfigDict(extra="forbid")

    reply: str
    action: AgentAction
    target: str | None = None
    artifacts: list[ArtifactOutput] = Field(default_factory=list)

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
        if self.action in {AgentAction.ASSIGN, AgentAction.TRANSFER}:
            if self.target is None:
                raise ValueError(f"'target' is required when action is '{self.action.value}'.")
            if self.artifacts:
                raise ValueError(f"'artifacts' must be empty when action is '{self.action.value}'.")
        elif self.action is AgentAction.FINAL:
            if self.target is not None:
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
    """Parse and validate a raw agent turn response against the JSON contract."""
    candidate = _extract_json_text(raw_text)
    try:
        parsed_obj: object = json.loads(candidate)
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
