import { useState } from "react";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronRight,
  FileText,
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
      return "Approval Gate · Finalize Output";
    case "handoff":
      return "Approval Gate · Agent Handoff";
    case "limit_reached":
      return "Approval Gate · Execution Limit Reached";
    case "tool_exec":
      return toolName
        ? `Approval Gate · Tool Execution (${toolName})`
        : "Approval Gate · Tool Execution";
    default:
      return `Approval Gate · ${actionKind}`;
  }
}

export function ApprovalCard({ approval, onRespond }: ApprovalCardProps) {
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showRejectBox, setShowRejectBox] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [expandedArtifacts, setExpandedArtifacts] = useState<Record<string, boolean>>({});

  const proposedArtifacts = extractProposedArtifacts(approval.payload);
  const isLimitReached = approval.action_kind === "limit_reached";
  const isHandoff = approval.action_kind === "handoff";
  const isToolExec = approval.action_kind === "tool_exec";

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
      setShowRejectBox(false);
      setFeedback("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit approval decision.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section
      className="approval-card"
      aria-label={`Pending approval ${approval.action_kind} from ${approval.agent_id}`}
    >
      <div className="approval-header">
        <div className="approval-title">
          {isToolExec && toolCommand ? (
            <Terminal size={15} aria-hidden="true" />
          ) : (
            <AlertTriangle size={15} aria-hidden="true" />
          )}
          <span>{titleForAction(approval.action_kind, toolName)}</span>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          {toolCategory && <StatusBadge status={toolCategory} />}
          <StatusBadge status={approval.status} />
        </div>
      </div>

      <div className="approval-meta">
        <span>agent: {approval.agent_id}</span>
        <span>task: {approval.task_id}</span>
        {toolPath && <span>path: {toolPath}</span>}
        {toolCwd && <span>cwd: {toolCwd}</span>}
        {isHandoff && handoffAction && <span>action: {handoffAction}</span>}
        {isHandoff && handoffTarget && <span>target: @{handoffTarget}</span>}
        {isLimitReached && turnCount !== undefined && <span>turns: {turnCount}</span>}
        {isLimitReached && hopCount !== undefined && <span>hops: {hopCount}</span>}
      </div>

      <p className="approval-summary">{approval.summary}</p>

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
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <FileText size={13} aria-hidden="true" />
                    <span>{artifact.name}</span>
                  </span>
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                    <span className="msg-time">{artifact.content.length} chars</span>
                    {expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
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

      <div className="approval-actions">
        {isLimitReached ? (
          <>
            <button
              type="button"
              className="btn btn-amber btn-sm"
              disabled={submitting}
              onClick={() => void submitChoice("extend", { extra_turns: 4 })}
            >
              Extend +4 turns
            </button>
            <button
              type="button"
              className="btn btn-success btn-sm"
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
              className="btn btn-success btn-sm"
              disabled={submitting}
              onClick={() => void submitChoice("approve")}
            >
              <Check size={13} aria-hidden="true" />
              <span>Approve</span>
            </button>
            <button
              type="button"
              className="btn btn-amber btn-sm"
              disabled={submitting}
              onClick={() => setShowRejectBox((open) => !open)}
            >
              Reject with Feedback
            </button>
          </>
        )}
        <button
          type="button"
          className="btn btn-danger btn-sm"
          disabled={submitting}
          onClick={() => void submitChoice("cancel")}
        >
          <XCircle size={13} aria-hidden="true" />
          <span>Cancel</span>
        </button>
      </div>

      {showRejectBox && (
        <div className="reject-box">
          <textarea
            className="text-area"
            rows={2}
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
            placeholder="Explain what the agent should revise..."
            aria-label="Rejection feedback"
            disabled={submitting}
          />
          <div style={{ display: "flex", gap: 6, justifyContent: "flex-end" }}>
            <button
              type="button"
              className="btn btn-sm"
              disabled={submitting}
              onClick={() => setShowRejectBox(false)}
            >
              Close
            </button>
            <button
              type="button"
              className="btn btn-amber btn-sm"
              disabled={submitting || !feedback.trim()}
              onClick={() => void submitChoice("reject", { feedback: feedback.trim() })}
            >
              Submit Rejection
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
