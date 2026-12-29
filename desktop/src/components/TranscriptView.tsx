import { useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  TerminalSquare,
  Wrench,
  XCircle,
} from "lucide-react";
import type {
  ApprovalResponse,
  EventEnvelope,
  MessageResponse,
  RespondApprovalRequest,
} from "../api/types";
import { ApprovalCard } from "./ApprovalCard";
import { DiffViewer } from "./DiffViewer";

export interface TranscriptViewProps {
  messages: MessageResponse[];
  approvals: ApprovalResponse[];
  events?: EventEnvelope[];
  hasChannel: boolean;
  onRespondApproval: (approvalId: string, payload: RespondApprovalRequest) => Promise<void>;
}

function cardVariant(authorKind: string): string {
  switch (authorKind.toLowerCase()) {
    case "human":
      return "msg-card--human";
    case "agent":
      return "msg-card--agent";
    default:
      return "msg-card--system";
  }
}

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return date.toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function ToolMessageCard({ msg }: { msg: MessageResponse }) {
  const [expanded, setExpanded] = useState(false);
  const lines = msg.content.split(/\r?\n/);
  const headerLine = lines[0] ?? msg.content;
  const body = lines.slice(1).join("\n").trim();
  const isError =
    headerLine.includes("· ERROR") ||
    headerLine.includes("· DENIED") ||
    headerLine.includes("· REJECTED");

  return (
    <div className={`tool-trace-card ${isError ? "tool-trace-card--error" : ""}`}>
      <button
        type="button"
        className="tool-trace-toggle"
        onClick={() => setExpanded((prev) => !prev)}
        aria-expanded={expanded}
      >
        <span className="tool-trace-title">
          {isError ? (
            <XCircle size={13} aria-hidden="true" />
          ) : (
            <CheckCircle2 size={13} aria-hidden="true" />
          )}
          <span className="tool-trace-text">{headerLine}</span>
        </span>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
          <time className="msg-time" dateTime={msg.created_at}>
            {formatTimestamp(msg.created_at)}
          </time>
          {body && (expanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />)}
        </span>
      </button>
      {expanded && body && (
        body.startsWith("--- ") ? (
          <DiffViewer diff={body} />
        ) : (
          <pre className="artifact-code">{body}</pre>
        )
      )}
    </div>
  );
}

export function TranscriptView({
  messages,
  approvals,
  events = [],
  hasChannel,
  onRespondApproval,
}: TranscriptViewProps) {
  const endRef = useRef<HTMLDivElement | null>(null);
  const toolEventCount = events.filter(
    (ev) => ev.type === "tool_call_executed" || ev.type === "tool_call_denied",
  ).length;

  useEffect(() => {
    const node = endRef.current;
    if (node && typeof node.scrollIntoView === "function") {
      node.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [messages.length, approvals.length]);

  if (!hasChannel && messages.length === 0 && approvals.length === 0) {
    return (
      <div className="transcript-scroll">
        <div className="empty-state">
          <TerminalSquare size={28} color="#60a5fa" aria-hidden="true" />
          <h3>Ready for a supervised run</h3>
          <p>
            Select a channel from the left sidebar or send a request below using optional{" "}
            <code>@agent</code> routing and per-task model overrides.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="transcript-scroll" aria-label="Channel transcript">
      {toolEventCount > 0 && (
        <div className="tool-summary-strip">
          <Wrench size={12} aria-hidden="true" />
          <span>{toolEventCount} tool call(s) recorded in this channel</span>
        </div>
      )}

      {messages.length === 0 && approvals.length === 0 && (
        <div className="empty-state">
          <p>No messages recorded in this channel yet.</p>
        </div>
      )}

      {messages.map((msg) => {
        if (msg.author_kind === "system" && msg.content.startsWith("[Tool:")) {
          return <ToolMessageCard key={msg.id} msg={msg} />;
        }
        return (
          <article key={msg.id} className={`msg-card ${cardVariant(msg.author_kind)}`}>
            <div className="msg-header">
              <span className="msg-author">{msg.author_label}</span>
              <time className="msg-time" dateTime={msg.created_at}>
                {formatTimestamp(msg.created_at)}
              </time>
            </div>
            <div className="msg-content">{msg.content}</div>
          </article>
        );
      })}

      {approvals.map((approval) => (
        <ApprovalCard
          key={approval.id}
          approval={approval}
          onRespond={onRespondApproval}
        />
      ))}

      <div ref={endRef} />
    </div>
  );
}
