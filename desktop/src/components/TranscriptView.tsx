import { useEffect, useRef } from "react";
import { TerminalSquare } from "lucide-react";
import type { ApprovalResponse, MessageResponse, RespondApprovalRequest } from "../api/types";
import { ApprovalCard } from "./ApprovalCard";

export interface TranscriptViewProps {
  messages: MessageResponse[];
  approvals: ApprovalResponse[];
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

export function TranscriptView({
  messages,
  approvals,
  hasChannel,
  onRespondApproval,
}: TranscriptViewProps) {
  const endRef = useRef<HTMLDivElement | null>(null);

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
            <code>@agent</code> routing.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="transcript-scroll" aria-label="Channel transcript">
      {messages.length === 0 && approvals.length === 0 && (
        <div className="empty-state">
          <p>No messages recorded in this channel yet.</p>
        </div>
      )}

      {messages.map((msg) => (
        <article key={msg.id} className={`msg-card ${cardVariant(msg.author_kind)}`}>
          <div className="msg-header">
            <span className="msg-author">{msg.author_label}</span>
            <time className="msg-time" dateTime={msg.created_at}>
              {formatTimestamp(msg.created_at)}
            </time>
          </div>
          <div className="msg-content">{msg.content}</div>
        </article>
      ))}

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
