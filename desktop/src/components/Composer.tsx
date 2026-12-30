import {
  type KeyboardEvent,
  type RefObject,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  ChevronDown,
  GitBranch,
  RefreshCw,
  Send,
  Shield,
} from "lucide-react";
import type { AgentSummary, WorkspaceResponse } from "../api/types";
import { ModelPicker } from "./ModelPicker";
import { useContainWheelScroll } from "../utils/scroll";

export interface ComposerProps {
  workspace: WorkspaceResponse | null;
  agents: AgentSummary[];
  leadAgentId?: string;
  models: string[];
  isFollowup?: boolean;
  disabled: boolean;
  submitting: boolean;
  textareaRef?: RefObject<HTMLTextAreaElement | null>;
  onOpenWorkspaceModal: () => void;
  onOpenStudio: () => void;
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

function policySummary(workspace: WorkspaceResponse | null): string {
  if (!workspace?.tools || !workspace.tools.enabled) {
    return "Supervised · Tools off";
  }
  const { file_write, shell_exec } = workspace.tools;
  const asks: string[] = [];
  if (file_write === "ask") {
    asks.push("write");
  }
  if (shell_exec === "ask") {
    asks.push("shell");
  }
  if (asks.length === 0) {
    return "Supervised · Auto tools";
  }
  return `Supervised · Ask ${asks.join("/")}`;
}

export function Composer({
  workspace,
  agents,
  leadAgentId,
  models,
  isFollowup = false,
  disabled,
  submitting,
  textareaRef,
  onOpenWorkspaceModal,
  onOpenStudio,
  onRefreshModels,
  onSubmit,
}: ComposerProps) {
  const [text, setText] = useState("");
  const [modelOverride, setModelOverride] = useState("");
  const [policyOpen, setPolicyOpen] = useState(false);
  const policyRef = useRef<HTMLDivElement | null>(null);
  const policyPopoverRef = useRef<HTMLDivElement | null>(null);

  useContainWheelScroll(policyPopoverRef, policyOpen && Boolean(workspace));

  const targetAgent = useMemo(
    () => detectTargetAgent(text, agents, leadAgentId),
    [text, agents, leadAgentId],
  );
  const defaultLabel = targetAgent
    ? `Default (${targetAgent.model})`
    : "Agent default";

  useEffect(() => {
    const node = textareaRef?.current;
    if (!node) {
      return;
    }
    node.style.height = "auto";
    node.style.height = `${Math.min(node.scrollHeight, 180)}px`;
  }, [text, textareaRef]);

  useEffect(() => {
    if (!policyOpen) {
      return;
    }
    const handleOutside = (event: MouseEvent) => {
      if (policyRef.current && !policyRef.current.contains(event.target as Node)) {
        setPolicyOpen(false);
      }
    };
    const handleEsc = (event: KeyboardEvent | globalThis.KeyboardEvent) => {
      if (event.key === "Escape") {
        setPolicyOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleEsc);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleEsc);
    };
  }, [policyOpen]);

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

  const showGitBranch = Boolean(workspace?.is_git_repo && workspace.git_branch);

  return (
    <div className="composer-shell">
      <div className="composer-card">
        <div className="composer-context-strip">
          <button
            type="button"
            className="context-chip context-chip--interactive"
            onClick={onOpenWorkspaceModal}
            disabled={disabled}
            title="Switch or open project"
          >
            <span className="context-chip-name">
              {workspace ? (workspace.is_scratch ? "No Project" : workspace.name) : "No project"}
            </span>
            <ChevronDown size={11} aria-hidden="true" />
          </button>

          {showGitBranch && (
            <>
              <span className="context-sep" aria-hidden="true">
                ·
              </span>
              <span className="context-chip context-chip--branch" title="Active Git branch">
                <GitBranch size={11} aria-hidden="true" />
                <span>{workspace?.git_branch}</span>
              </span>
            </>
          )}

          {agents.length > 0 && (
            <>
              <span className="context-sep" aria-hidden="true">
                ·
              </span>
              <div className="context-mentions" aria-label="Route to agent">
                {agents.map((agent) => {
                  const isTarget = targetAgent?.id === agent.id && text.includes(`@${agent.id}`);
                  return (
                    <button
                      key={agent.id}
                      type="button"
                      className={`mention-chip ${isTarget ? "mention-chip--active" : ""}`}
                      disabled={disabled || submitting}
                      onClick={() => insertMention(agent.id)}
                      title={`${agent.name} — ${agent.role}`}
                    >
                      @{agent.id}
                    </button>
                  );
                })}
              </div>
            </>
          )}
        </div>

        <textarea
          ref={textareaRef}
          className="composer-textarea"
          rows={1}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={
            isFollowup
              ? "Reply in this thread, @ to mention agent, Ctrl+Enter to send"
              : "Start a new run, @ to mention agent, Ctrl+Enter to send"
          }
          aria-label="Task request"
          disabled={disabled || submitting}
        />

        <div className="composer-utility-bar">
          <div className="composer-utility-left">
            <ModelPicker
              ariaLabel="Task model override"
              value={modelOverride}
              models={models}
              allowDefault
              defaultLabel={defaultLabel}
              compact
              placement="top"
              disabled={disabled || submitting}
              onChange={setModelOverride}
            />
            {onRefreshModels && (
              <button
                type="button"
                className="icon-btn icon-btn--xs"
                aria-label="Refresh 9Router models"
                title="Refresh models from 9Router"
                disabled={disabled || submitting}
                onClick={onRefreshModels}
              >
                <RefreshCw size={12} aria-hidden="true" />
              </button>
            )}
          </div>

          <div className="composer-utility-right">
            <div className="policy-popover-root" ref={policyRef}>
              <button
                type="button"
                className="policy-chip"
                onClick={() => setPolicyOpen((prev) => !prev)}
                aria-expanded={policyOpen}
                title="Inspect approval & tool execution policy"
              >
                <Shield size={11} aria-hidden="true" />
                <span>{policySummary(workspace)}</span>
                <ChevronDown size={11} aria-hidden="true" />
              </button>

              {policyOpen && workspace && (
                <div
                  ref={policyPopoverRef}
                  className="policy-popover"
                  role="dialog"
                  aria-label="Tool policy"
                >
                  <div className="policy-popover-title">Execution Policy</div>
                  <div className="policy-row">
                    <span>Approval gates</span>
                    <span>{workspace.approval_on.join(", ") || "none"}</span>
                  </div>
                  <div className="policy-row">
                    <span>Read-only tools</span>
                    <span>{workspace.tools.enabled ? workspace.tools.read_only : "off"}</span>
                  </div>
                  <div className="policy-row">
                    <span>File write tools</span>
                    <span>{workspace.tools.enabled ? workspace.tools.file_write : "off"}</span>
                  </div>
                  <div className="policy-row">
                    <span>Shell commands</span>
                    <span>{workspace.tools.enabled ? workspace.tools.shell_exec : "off"}</span>
                  </div>
                  <button
                    type="button"
                    className="btn btn-sm"
                    style={{ width: "100%", marginTop: 8, justifyContent: "center" }}
                    onClick={() => {
                      setPolicyOpen(false);
                      onOpenStudio();
                    }}
                  >
                    Configure in Studio
                  </button>
                </div>
              )}
            </div>

            <button
              type="button"
              className="btn-send"
              disabled={disabled || submitting || !text.trim()}
              onClick={() => void handleSend()}
            >
              <Send size={13} aria-hidden="true" />
              <span>{submitting ? "Sending…" : "Send"}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
