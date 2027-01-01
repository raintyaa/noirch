import {
  type KeyboardEvent,
  type RefObject,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  BookOpen,
  ChevronDown,
  GitBranch,
  RefreshCw,
  Reply,
  Send,
  Shield,
  Square,
  X,
} from "lucide-react";
import type {
  AgentSummary,
  QuotedReply,
  WorkspaceLibraryResponse,
  WorkspaceResponse,
} from "../api/types";
import { formatQuotedReplyPrompt } from "../utils/format";
import { ModelPicker } from "./ModelPicker";
import { useContainWheelScroll } from "../utils/scroll";

export interface ComposerProps {
  workspace: WorkspaceResponse | null;
  agents: AgentSummary[];
  leadAgentId?: string;
  models: string[];
  library?: WorkspaceLibraryResponse | null;
  selectedRules?: string[];
  selectedSkills?: string[];
  isFollowup?: boolean;
  disabled: boolean;
  submitting: boolean;
  isWorking?: boolean;
  stopping?: boolean;
  quotedReply?: QuotedReply | null;
  textareaRef?: RefObject<HTMLTextAreaElement | null>;
  onOpenWorkspaceModal: () => void;
  onOpenStudio: () => void;
  onRefreshModels?: () => void;
  onChangeLibrarySelection?: (rules: string[], skills: string[]) => void;
  onSaveLibraryDefaults?: () => Promise<void>;
  onClearQuote?: () => void;
  onStop?: () => void;
  onSubmit: (requestText: string, modelOverride: string | null) => Promise<void>;
}

function formatEstTok(tokens: number): string {
  if (tokens >= 1000) {
    return `~${(tokens / 1000).toFixed(1)}k tok`;
  }
  return `~${tokens} tok`;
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
    return "Tools off";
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
    return "Auto tools";
  }
  return `Ask ${asks.join("/")}`;
}

export function Composer({
  workspace,
  agents,
  leadAgentId,
  models,
  library = null,
  selectedRules = [],
  selectedSkills = [],
  isFollowup = false,
  disabled,
  submitting,
  isWorking = false,
  stopping = false,
  quotedReply = null,
  textareaRef,
  onOpenWorkspaceModal,
  onOpenStudio,
  onRefreshModels,
  onChangeLibrarySelection,
  onSaveLibraryDefaults,
  onClearQuote,
  onStop,
  onSubmit,
}: ComposerProps) {
  const [text, setText] = useState("");
  const [modelOverride, setModelOverride] = useState("");
  const [policyOpen, setPolicyOpen] = useState(false);
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [libraryQuery, setLibraryQuery] = useState("");
  const policyRef = useRef<HTMLDivElement | null>(null);
  const policyPopoverRef = useRef<HTMLDivElement | null>(null);
  const libraryRef = useRef<HTMLDivElement | null>(null);
  const libraryPopoverRef = useRef<HTMLDivElement | null>(null);

  useContainWheelScroll(policyPopoverRef, policyOpen && Boolean(workspace));
  useContainWheelScroll(libraryPopoverRef, libraryOpen && Boolean(library));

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
    if (!policyOpen && !libraryOpen) {
      return;
    }
    const handleOutside = (event: MouseEvent) => {
      if (policyOpen && policyRef.current && !policyRef.current.contains(event.target as Node)) {
        setPolicyOpen(false);
      }
      if (libraryOpen && libraryRef.current && !libraryRef.current.contains(event.target as Node)) {
        setLibraryOpen(false);
      }
    };
    const handleEsc = (event: KeyboardEvent | globalThis.KeyboardEvent) => {
      if (event.key === "Escape") {
        setPolicyOpen(false);
        setLibraryOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleEsc);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleEsc);
    };
  }, [policyOpen, libraryOpen]);

  const activeCount = selectedRules.length + selectedSkills.length;

  const estActiveTokens = useMemo(() => {
    if (!library) {
      return 0;
    }
    const ruleSet = new Set(selectedRules);
    const skillSet = new Set(selectedSkills);
    let total = 0;
    for (const r of library.rules) {
      if (ruleSet.has(r.id)) {
        total += r.est_tokens;
      }
    }
    for (const s of library.skills) {
      if (skillSet.has(s.id)) {
        total += s.est_tokens;
      }
    }
    return total;
  }, [library, selectedRules, selectedSkills]);

  const filteredLibraryRules = useMemo(() => {
    const items = library?.rules ?? [];
    const q = libraryQuery.trim().toLowerCase();
    if (!q) {
      return items;
    }
    return items.filter(
      (i) => i.name.toLowerCase().includes(q) || i.id.toLowerCase().includes(q) || i.category.toLowerCase().includes(q),
    );
  }, [library, libraryQuery]);

  const filteredLibrarySkills = useMemo(() => {
    const items = library?.skills ?? [];
    const q = libraryQuery.trim().toLowerCase();
    if (!q) {
      return items;
    }
    return items.filter(
      (i) => i.name.toLowerCase().includes(q) || i.id.toLowerCase().includes(q) || i.category.toLowerCase().includes(q),
    );
  }, [library, libraryQuery]);

  const toggleRule = (id: string) => {
    if (!onChangeLibrarySelection) {
      return;
    }
    const next = selectedRules.includes(id)
      ? selectedRules.filter((r) => r !== id)
      : [...selectedRules, id];
    onChangeLibrarySelection(next, selectedSkills);
  };

  const toggleSkill = (id: string) => {
    if (!onChangeLibrarySelection) {
      return;
    }
    const next = selectedSkills.includes(id)
      ? selectedSkills.filter((s) => s !== id)
      : [...selectedSkills, id];
    onChangeLibrarySelection(selectedRules, next);
  };

  const applyQuickPack = (pack: "natural" | "coding" | "remotion" | "academic" | "clear") => {
    if (!onChangeLibrarySelection || !library) {
      return;
    }
    const hasRule = (id: string) => library.rules.some((r) => r.id === id);
    const hasSkill = (id: string) => library.skills.some((s) => s.id === id);
    if (pack === "clear") {
      onChangeLibrarySelection([], []);
      return;
    }
    if (pack === "natural") {
      onChangeLibrarySelection(
        ["builtin:natural-team", "builtin:token-saver", "no-ai-slop"].filter(hasRule),
        ["caveman"].filter(hasSkill),
      );
      return;
    }
    if (pack === "coding") {
      onChangeLibrarySelection(
        ["builtin:natural-team", "builtin:token-saver", "ponytail", "git-github-workflow"].filter(hasRule),
        ["plan-first", "lean-build", "systematic-debugging", "verify-before-done"].filter(hasSkill),
      );
      return;
    }
    if (pack === "remotion") {
      onChangeLibrarySelection(
        ["builtin:natural-team", "builtin:token-saver", "no-ai-slop"].filter(hasRule),
        ["remotion-best-practices", "video-motion-craft", "ffmpeg-skill"].filter(hasSkill),
      );
      return;
    }
    onChangeLibrarySelection(
      ["builtin:natural-team", "apa7_citation_rules", "no-ai-slop"].filter(hasRule),
      ["academic-paper-builder", "deep-research"].filter(hasSkill),
    );
  };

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

  useEffect(() => {
    if (quotedReply) {
      textareaRef?.current?.focus();
    }
  }, [quotedReply, textareaRef]);

  const handleSend = async () => {
    const cleaned = text.trim();
    if (!cleaned || disabled || submitting || isWorking) {
      return;
    }
    const outbound = quotedReply
      ? formatQuotedReplyPrompt(cleaned, quotedReply, { routeToQuotedAgent: true })
      : cleaned;
    try {
      await onSubmit(outbound, modelOverride.trim() || null);
      setText("");
      if (quotedReply) {
        onClearQuote?.();
      }
    } catch {
      // Preserve draft text; parent displays the error banner.
    }
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== "Enter" || event.nativeEvent.isComposing) {
      return;
    }
    if (event.ctrlKey || event.metaKey) {
      event.preventDefault();
      const target = event.currentTarget;
      const start = target.selectionStart ?? text.length;
      const end = target.selectionEnd ?? text.length;
      const nextValue = `${text.slice(0, start)}\n${text.slice(end)}`;
      const nextCaret = start + 1;
      setText(nextValue);
      window.requestAnimationFrame(() => {
        target.setSelectionRange(nextCaret, nextCaret);
      });
      return;
    }
    if (!event.shiftKey && !event.altKey) {
      event.preventDefault();
      if (!isWorking) {
        void handleSend();
      }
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

        {quotedReply && (
          <div className="quote-preview-bar quote-preview-bar--composer" role="note" aria-label="Quoted reply preview">
            <div className="quote-preview-main">
              <div className="quote-preview-meta">
                <Reply size={11} aria-hidden="true" />
                <span>Replying to {quotedReply.authorLabel}</span>
              </div>
              <div className="quote-preview-text">{quotedReply.text}</div>
            </div>
            {onClearQuote && (
              <button
                type="button"
                className="quote-preview-close"
                aria-label="Remove quoted reply"
                title="Remove quote"
                onClick={onClearQuote}
              >
                <X size={12} aria-hidden="true" />
              </button>
            )}
          </div>
        )}

        <textarea
          ref={textareaRef}
          className="composer-textarea"
          rows={1}
          spellCheck={false}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={
            isWorking
              ? "Agent is working · click Stop to cancel or draft your next message"
              : isFollowup
                ? "Reply in this thread · Enter to send, Shift/Ctrl+Enter for newline"
                : "Start a new run · Enter to send, Shift/Ctrl+Enter for newline"
          }
          aria-label="Task request"
          disabled={disabled}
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
            {library && (
              <div className="policy-popover-root" ref={libraryRef}>
                <button
                  type="button"
                  className="policy-chip"
                  onClick={() => setLibraryOpen((prev) => !prev)}
                  aria-expanded={libraryOpen}
                  aria-label="Select rules and skills"
                  title="Choose intact rules & skills injected into every turn"
                >
                  <BookOpen size={11} aria-hidden="true" />
                  <span>
                    Rules &amp; Skills{activeCount > 0 ? ` (${activeCount})` : ""}
                  </span>
                  <ChevronDown size={11} aria-hidden="true" />
                </button>

                {libraryOpen && (
                  <div
                    ref={libraryPopoverRef}
                    className="library-popover"
                    role="dialog"
                    aria-label="Rules and skills selector"
                  >
                    <div className="library-popover-head">
                      <strong>Rules &amp; Skills</strong>
                      <span className="library-tok-summary">
                        {formatEstTok(estActiveTokens)} intact ·{" "}
                        {Math.max(0, library.skills.length - selectedSkills.length)} on-demand
                      </span>
                    </div>

                    <div className="library-pack-row">
                      <button type="button" className="preset-chip" onClick={() => applyQuickPack("natural")}>
                        Natural + Saver
                      </button>
                      <button type="button" className="preset-chip" onClick={() => applyQuickPack("coding")}>
                        Coding
                      </button>
                      <button type="button" className="preset-chip" onClick={() => applyQuickPack("remotion")}>
                        Remotion
                      </button>
                      <button type="button" className="preset-chip" onClick={() => applyQuickPack("academic")}>
                        Kuliah
                      </button>
                      <button type="button" className="preset-chip" onClick={() => applyQuickPack("clear")}>
                        Clear
                      </button>
                    </div>

                    <input
                      type="search"
                      className="text-input library-search-input"
                      value={libraryQuery}
                      onChange={(e) => setLibraryQuery(e.target.value)}
                      placeholder="Filter rules & skills..."
                      aria-label="Filter rules and skills"
                    />

                    <div className="library-scroll-list">
                      {filteredLibraryRules.length > 0 && (
                        <>
                          <div className="library-section-label">Rules</div>
                          {filteredLibraryRules.map((item) => (
                            <label key={item.id} className="library-check-item">
                              <input
                                type="checkbox"
                                checked={selectedRules.includes(item.id)}
                                onChange={() => toggleRule(item.id)}
                              />
                              <span className="library-check-meta">
                                <span className="library-check-name">{item.name}</span>
                                <span className="library-check-sub">
                                  {item.category} · {formatEstTok(item.est_tokens)}
                                </span>
                              </span>
                            </label>
                          ))}
                        </>
                      )}

                      {filteredLibrarySkills.length > 0 && (
                        <>
                          <div className="library-section-label">Skills (100% intact)</div>
                          {filteredLibrarySkills.map((item) => (
                            <label key={item.id} className="library-check-item">
                              <input
                                type="checkbox"
                                checked={selectedSkills.includes(item.id)}
                                onChange={() => toggleSkill(item.id)}
                              />
                              <span className="library-check-meta">
                                <span className="library-check-name">{item.id}</span>
                                <span className="library-check-sub">
                                  {item.category} · {formatEstTok(item.est_tokens)}
                                </span>
                              </span>
                            </label>
                          ))}
                        </>
                      )}
                    </div>

                    {onSaveLibraryDefaults && (
                      <button
                        type="button"
                        className="btn btn-sm"
                        style={{ width: "100%", justifyContent: "center" }}
                        onClick={() => {
                          void onSaveLibraryDefaults();
                          setLibraryOpen(false);
                        }}
                      >
                        Save as workspace default
                      </button>
                    )}
                  </div>
                )}
              </div>
            )}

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

            {isWorking ? (
              <button
                type="button"
                className="btn-stop"
                disabled={stopping || !onStop}
                onClick={onStop}
                aria-label="Stop running agent"
                title="Stop running agent"
              >
                <Square size={12} fill="currentColor" aria-hidden="true" />
                <span>{stopping ? "Stopping…" : "Stop"}</span>
              </button>
            ) : (
              <button
                type="button"
                className="btn-send"
                disabled={disabled || submitting || !text.trim()}
                onClick={() => void handleSend()}
              >
                <Send size={13} aria-hidden="true" />
                <span>{submitting ? "Sending…" : "Send"}</span>
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
