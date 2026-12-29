import { type KeyboardEvent, type RefObject, useMemo, useState } from "react";
import { RefreshCw, Send } from "lucide-react";
import type { AgentSummary } from "../api/types";
import { ModelPicker } from "./ModelPicker";

export interface ComposerProps {
  agents: AgentSummary[];
  leadAgentId?: string;
  models: string[];
  disabled: boolean;
  submitting: boolean;
  textareaRef?: RefObject<HTMLTextAreaElement | null>;
  onRefreshModels?: () => void;
  onSubmit: (requestText: string, modelOverride: string | null) => Promise<void>;
}

function detectTargetAgent(
  text: string,
  agents: AgentSummary[],
  leadAgentId?: string,
): AgentSummary | undefined {
  const match = /^\s*@([A-Za-z0-9_-]+)/.exec(text);
  if (match) {
    const matched = agents.find((a) => a.id === match[1]);
    if (matched) {
      return matched;
    }
  }
  return agents.find((a) => a.id === leadAgentId) ?? agents[0];
}

export function Composer({
  agents,
  leadAgentId,
  models,
  disabled,
  submitting,
  textareaRef,
  onRefreshModels,
  onSubmit,
}: ComposerProps) {
  const [text, setText] = useState("");
  const [modelOverride, setModelOverride] = useState("");

  const targetAgent = useMemo(
    () => detectTargetAgent(text, agents, leadAgentId),
    [text, agents, leadAgentId],
  );
  const defaultLabel = targetAgent
    ? `Agent default (${targetAgent.model})`
    : "Agent default";

  const insertMention = (agentId: string) => {
    const token = `@${agentId} `;
    setText((prev) => {
      if (!prev.trim()) {
        return token;
      }
      if (prev.includes(`@${agentId}`)) {
        return prev;
      }
      return `${token}${prev}`;
    });
    textareaRef?.current?.focus();
  };

  const handleSend = async () => {
    const cleaned = text.trim();
    if (!cleaned || disabled || submitting) {
      return;
    }
    try {
      await onSubmit(cleaned, modelOverride.trim() || null);
      setText("");
    } catch {
      // Preserve draft text; parent displays the error banner.
    }
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      void handleSend();
    }
  };

  return (
    <div className="composer">
      <div className="composer-toolbar">
        {agents.length > 0 && (
          <div className="mention-row">
            <span className="mention-label">Route:</span>
            {agents.map((agent) => (
              <button
                key={agent.id}
                type="button"
                className="mention-chip"
                disabled={disabled || submitting}
                onClick={() => insertMention(agent.id)}
                title={`${agent.name} — ${agent.role}`}
              >
                @{agent.id}
              </button>
            ))}
          </div>
        )}

        <div className="composer-model-row">
          <span className="mention-label">Model:</span>
          <ModelPicker
            ariaLabel="Task model override"
            value={modelOverride}
            models={models}
            allowDefault
            defaultLabel={defaultLabel}
            compact
            disabled={disabled || submitting}
            onChange={setModelOverride}
          />
          {onRefreshModels && (
            <button
              type="button"
              className="btn btn-sm"
              aria-label="Refresh 9Router models"
              title="Refresh models from 9Router"
              disabled={disabled || submitting}
              onClick={onRefreshModels}
            >
              <RefreshCw size={11} aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      <div className="composer-input-row">
        <textarea
          ref={textareaRef}
          className="composer-textarea"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Start a new task (e.g. @architect Draft a launch checklist...)"
          aria-label="Task request"
          disabled={disabled || submitting}
        />
        <button
          type="button"
          className="btn btn-primary"
          disabled={disabled || submitting || !text.trim()}
          onClick={() => void handleSend()}
        >
          <Send size={14} aria-hidden="true" />
          <span>{submitting ? "Sending..." : "Send"}</span>
        </button>
      </div>

      <span className="composer-hint">
        Press Ctrl+Enter to submit · supervised approval mode
        {modelOverride ? ` · override: ${modelOverride}` : ""}
      </span>
    </div>
  );
}
