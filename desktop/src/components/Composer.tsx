import { type KeyboardEvent, type RefObject, useState } from "react";
import { Send } from "lucide-react";
import type { AgentSummary } from "../api/types";

export interface ComposerProps {
  agents: AgentSummary[];
  disabled: boolean;
  submitting: boolean;
  textareaRef?: RefObject<HTMLTextAreaElement | null>;
  onSubmit: (requestText: string) => Promise<void>;
}

export function Composer({
  agents,
  disabled,
  submitting,
  textareaRef,
  onSubmit,
}: ComposerProps) {
  const [text, setText] = useState("");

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
      await onSubmit(cleaned);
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

      <div className="composer-input-row">
        <textarea
          ref={textareaRef}
          className="composer-textarea"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="Start a new task (e.g. @strategist Draft a launch checklist...)"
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

      <span className="composer-hint">Press Ctrl+Enter to submit · supervised approval mode</span>
    </div>
  );
}
