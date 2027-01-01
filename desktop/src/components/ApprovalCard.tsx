import { useEffect, useRef, useState } from "react";
import {
  Check,
  ChevronDown,
  ChevronRight,
  FileText,
  HelpCircle,
  Send,
  Terminal,
  XCircle,
} from "lucide-react";
import type {
  ApprovalChoice,
  ApprovalResponse,
  ProposedArtifact,
  RespondApprovalRequest,
} from "../api/types";
import { DiffViewer } from "./DiffViewer";
import { MarkdownContent } from "./MarkdownContent";
import { StatusBadge } from "./StatusBadge";

export interface ApprovalCardProps {
  approval: ApprovalResponse;
  onRespond: (approvalId: string, payload: RespondApprovalRequest) => Promise<void>;
}

function extractProposedArtifacts(payload: Record<string, unknown>): ProposedArtifact[] {
  const raw = payload.artifacts;
  if (!Array.isArray(raw)) {
    return [];
  }
  const results: ProposedArtifact[] = [];
  for (const item of raw) {
    if (
      item &&
      typeof item === "object" &&
      typeof (item as Record<string, unknown>).name === "string" &&
      typeof (item as Record<string, unknown>).content === "string"
    ) {
      results.push({
        name: (item as Record<string, unknown>).name as string,
        content: (item as Record<string, unknown>).content as string,
      });
    }
  }
  return results;
}

function titleForAction(actionKind: string, toolName?: string): string {
  switch (actionKind) {
    case "finalize":
      return "Approval Required · Finalize Draft";
    case "handoff":
      return "Approval Required · Agent Handoff";
    case "limit_reached":
      return "Approval Required · Execution Limit";
    case "ask_human":
      return "Question for You";
    case "tool_exec":
      return toolName
        ? `Approval Required · ${toolName}`
        : "Approval Required · Tool Execution";
    default:
      return `Approval Required · ${actionKind}`;
  }
}

export function ApprovalCard({ approval, onRespond }: ApprovalCardProps) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState("");
  const [expandedArtifacts, setExpandedArtifacts] = useState<Record<string, boolean>>({});
  const answerRef = useRef<HTMLTextAreaElement | null>(null);

  const proposedArtifacts = extractProposedArtifacts(approval.payload);
  const isLimitReached = approval.action_kind === "limit_reached";
  const isHandoff = approval.action_kind === "handoff";
  const isToolExec = approval.action_kind === "tool_exec";
  const isQuestion = approval.action_kind === "ask_human";

  useEffect(() => {
    if (!isQuestion) {
      return;
    }
    const node = answerRef.current;
    if (!node) {
      return;
    }
    node.style.height = "auto";
    node.style.height = `${Math.min(node.scrollHeight, 180)}px`;
  }, [feedback, isQuestion]);

  const handoffAction =
    typeof approval.payload.action === "string" ? approval.payload.action : undefined;
  const handoffTarget =
    typeof approval.payload.target === "string" ? approval.payload.target : undefined;
  const turnCount =
    typeof approval.payload.turn_count === "number" ? approval.payload.turn_count : undefined;
  const hopCount =
    typeof approval.payload.hop_count === "number" ? approval.payload.hop_count : undefined;
  const toolName =
    typeof approval.payload.tool === "string" ? approval.payload.tool : undefined;
  const toolCategory =
    typeof approval.payload.category === "string" ? approval.payload.category : undefined;
  const toolDiff =
    typeof approval.payload.diff === "string" && approval.payload.diff.trim()
      ? approval.payload.diff
      : undefined;
  const toolCommand =
    typeof approval.payload.command === "string" ? approval.payload.command : undefined;
  const toolCwd = typeof approval.payload.cwd === "string" ? approval.payload.cwd : undefined;
  const toolPath = typeof approval.payload.path === "string" ? approval.payload.path : undefined;

  const toggleArtifact = (name: string) => {
    setExpandedArtifacts((prev) => ({ ...prev, [name]: !prev[name] }));
  };

  const submitChoice = async (choice: ApprovalChoice, extra?: Partial<RespondApprovalRequest>) => {
    setSubmitting(true);
    setError(null);
    try {
      await onRespond(approval.id, { choice, ...extra });
      setFeedback("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit approval decision.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleReject = () => {
    const trimmed = feedback.trim();
    if (trimmed) {
      void submitChoice("reject", { feedback: trimmed });
      return;
    }
    setError("Add brief feedback before rejecting so the agent knows what to revise.");
  };

  const handleSendAnswer = () => {
    const trimmed = feedback.trim();
    if (!trimmed) {
      setError("Write a short answer or preference before sending.");
      return;
    }
    void submitChoice("approve", { feedback: trimmed });
  };

  return (
    <section
      className={`approval-card ${isQuestion ? "approval-card--question" : ""}`}
      aria-label={
        isQuestion
          ? `Question from ${approval.agent_id}`
          : `Pending approval ${approval.action_kind} from ${approval.agent_id}`
      }
    >
      <div className="approval-header">
        <div className="approval-title">
          {isQuestion ? (
            <HelpCircle size={13} aria-hidden="true" />
          ) : (
            <span className="approval-dot" aria-hidden="true" />
          )}
          {isToolExec && toolCommand && <Terminal size={13} aria-hidden="true" />}
          <span>{titleForAction(approval.action_kind, toolName)}</span>
          {toolPath && <code className="approval-target-path">{toolPath}</code>}
        </div>
        <div className="approval-header-badges">
          {toolCategory && <StatusBadge status={toolCategory} />}
          <span className="approval-agent-tag">@{approval.agent_id}</span>
        </div>
      </div>

      <div className="approval-body">
        {isQuestion ? (
          <div className="approval-question-body">
            <MarkdownContent content={approval.summary} />
          </div>
        ) : (
          <p className="approval-summary">{approval.summary}</p>
        )}

        {(toolCwd || (isHandoff && handoffTarget) || (isLimitReached && turnCount !== undefined)) && (
          <div className="approval-meta">
            {toolCwd && <span>cwd: {toolCwd}</span>}
            {isHandoff && handoffAction && <span>action: {handoffAction}</span>}
            {isHandoff && handoffTarget && <span>target: @{handoffTarget}</span>}
            {isLimitReached && turnCount !== undefined && <span>turns: {turnCount}</span>}
            {isLimitReached && hopCount !== undefined && <span>hops: {hopCount}</span>}
          </div>
        )}

        {isToolExec && toolCommand && (
          <pre className="command-preview">{`$ ${toolCommand}`}</pre>
        )}

        {isToolExec && toolDiff && <DiffViewer diff={toolDiff} />}

        {proposedArtifacts.length > 0 && (
          <div className="approval-artifacts">
            {proposedArtifacts.map((artifact) => {
              const expanded = Boolean(expandedArtifacts[artifact.name]);
              return (
                <div key={artifact.name} className="artifact-preview-box">
                  <button
                    type="button"
                    className="artifact-preview-toggle"
                    onClick={() => toggleArtifact(artifact.name)}
                    aria-expanded={expanded}
                  >
                    <span className="artifact-preview-name">
                      <FileText size={13} aria-hidden="true" />
                      <span>{artifact.name}</span>
                    </span>
                    <span className="artifact-preview-meta">
                      <span>{artifact.content.length} chars</span>
                      {expanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                    </span>
                  </button>
                  {expanded && <pre className="artifact-code">{artifact.content}</pre>}
                </div>
              );
            })}
          </div>
        )}

        {error && (
          <div className="approval-error" role="alert">
            {error}
          </div>
        )}

        {isQuestion ? (
          <div className="question-reply-box">
            <textarea
              ref={answerRef}
              className="question-reply-textarea"
              rows={2}
              spellCheck={false}
              value={feedback}
              onChange={(e) => {
                setFeedback(e.target.value);
                if (error) {
                  setError(null);
                }
              }}
              placeholder="Write your answer or preference… (Enter to send, Shift/Ctrl+Enter for newline)"
              aria-label="Answer for agent"
              disabled={submitting}
              onKeyDown={(e) => {
                if (e.key !== "Enter" || e.nativeEvent.isComposing) {
                  return;
                }
                if (e.ctrlKey || e.metaKey) {
                  e.preventDefault();
                  const target = e.currentTarget;
                  const start = target.selectionStart ?? feedback.length;
                  const end = target.selectionEnd ?? feedback.length;
                  const nextValue = `${feedback.slice(0, start)}\n${feedback.slice(end)}`;
                  const nextCaret = start + 1;
                  setFeedback(nextValue);
                  window.requestAnimationFrame(() => {
                    target.setSelectionRange(nextCaret, nextCaret);
                  });
                  return;
                }
                if (!e.shiftKey && !e.altKey) {
                  e.preventDefault();
                  if (feedback.trim()) {
                    handleSendAnswer();
                  }
                }
              }}
            />
            <div className="question-reply-actions">
              <button
                type="button"
                className="btn-ghost-danger"
                disabled={submitting}
                onClick={() => void submitChoice("cancel")}
                title="Cancel run"
                aria-label="Cancel"
              >
                <XCircle size={13} aria-hidden="true" />
              </button>
              <button
                type="button"
                className="btn btn-alabaster btn-sm"
                disabled={submitting || !feedback.trim()}
                onClick={handleSendAnswer}
              >
                <Send size={12} aria-hidden="true" />
                <span>Send Answer</span>
              </button>
            </div>
          </div>
        ) : (
          <div className="approval-actions-bar">
            {isLimitReached ? (
              <>
                <button
                  type="button"
                  className="btn btn-alabaster btn-sm"
                  disabled={submitting}
                  onClick={() => void submitChoice("extend", { extra_turns: 4 })}
                >
                  Extend +4 turns
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={submitting}
                  onClick={() => void submitChoice("finalize_draft")}
                >
                  Finalize Draft
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  className="btn btn-alabaster btn-sm"
                  disabled={submitting}
                  onClick={() => void submitChoice("approve")}
                >
                  <Check size={13} aria-hidden="true" />
                  <span>Approve</span>
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={submitting}
                  onClick={handleReject}
                >
                  Reject
                </button>
              </>
            )}

            {!isLimitReached && (
              <input
                type="text"
                className="approval-feedback-input"
                value={feedback}
                onChange={(e) => {
                  setFeedback(e.target.value);
                  if (error) {
                    setError(null);
                  }
                }}
                placeholder="Feedback for revision…"
                aria-label="Rejection feedback"
                disabled={submitting}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && feedback.trim()) {
                    e.preventDefault();
                    void submitChoice("reject", { feedback: feedback.trim() });
                  }
                }}
              />
            )}

            <button
              type="button"
              className="btn-ghost-danger"
              disabled={submitting}
              onClick={() => void submitChoice("cancel")}
              title="Cancel run"
              aria-label="Cancel"
            >
              <XCircle size={13} aria-hidden="true" />
            </button>
          </div>
        )}
      </div>
    </section>
  );
}
