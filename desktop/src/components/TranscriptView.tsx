import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CornerDownRight,
  FileCode2,
  Wrench,
  XCircle,
} from "lucide-react";
import type {
  AgentSummary,
  ApprovalResponse,
  EventEnvelope,
  MessageResponse,
  RespondApprovalRequest,
  TaskResponse,
  WorkspaceResponse,
} from "../api/types";
import { formatRelativeTime } from "../utils/format";
import { AgentAvatar } from "./AgentAvatar";
import { ApprovalCard } from "./ApprovalCard";
import { NoirchMark } from "./ConnectionBar";
import { DiffViewer } from "./DiffViewer";

export interface TranscriptViewProps {
  workspace: WorkspaceResponse | null;
  tasks: TaskResponse[];
  messages: MessageResponse[];
  approvals: ApprovalResponse[];
  events?: EventEnvelope[];
  hasChannel: boolean;
  onSelectAgent?: (agentId: string) => void;
  onRespondApproval: (approvalId: string, payload: RespondApprovalRequest) => Promise<void>;
}

function ToolMessageCard({ msg }: { msg: MessageResponse }) {
  const [expanded, setExpanded] = useState(false);
  const lines = msg.content.split(/\r?\n/);
  const headerLine = lines[0] ?? msg.content;
  const cleanHeader = headerLine.replace(/^\[Tool:\s*/, "").replace(/\]$/, "");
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
            <XCircle size={13} className="tool-icon--error" aria-hidden="true" />
          ) : (
            <CheckCircle2 size={13} className="tool-icon--ok" aria-hidden="true" />
          )}
          <FileCode2 size={12} className="tool-icon--muted" aria-hidden="true" />
          <span className="tool-trace-text">{cleanHeader}</span>
        </span>
        <span className="tool-trace-right">
          <time className="msg-time" dateTime={msg.created_at}>
            {formatRelativeTime(msg.created_at)}
          </time>
          {body && (expanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />)}
        </span>
      </button>
      {expanded && body && (
        body.startsWith("--- ") ? (
          <DiffViewer diff={body} />
        ) : (
          <pre className="artifact-code tool-trace-body">{body}</pre>
        )
      )}
    </div>
  );
}

export function TranscriptView({
  workspace,
  tasks,
  messages,
  approvals,
  events = [],
  hasChannel,
  onSelectAgent,
  onRespondApproval,
}: TranscriptViewProps) {
  const endRef = useRef<HTMLDivElement | null>(null);
  const agents = workspace?.agents ?? [];

  const agentMap = useMemo(() => {
    const map = new Map<string, AgentSummary>();
    for (const agent of agents) {
      map.set(agent.id, agent);
    }
    return map;
  }, [agents]);

  const taskModelMap = useMemo(() => {
    const map = new Map<string, string | null>();
    for (const task of tasks) {
      map.set(task.id, task.model_override);
    }
    return map;
  }, [tasks]);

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
      <div className="transcript-scroll transcript-scroll--empty">
        <div className="home-empty-state">
          <div className="home-mark-wrap">
            <NoirchMark size={30} />
          </div>
          <h1 className="home-heading">
            {workspace ? `Ready in ${workspace.name}` : "Noirch"}
          </h1>
          {agents.length > 0 && (
            <div className="home-roster" aria-label="Workspace agents">
              <div className="avatar-stack">
                {agents.slice(0, 5).map((agent) => (
                  <AgentAvatar
                    key={agent.id}
                    agentId={agent.id}
                    name={agent.name}
                    model={agent.model}
                    size="sm"
                    title={`@${agent.id} · ${agent.model}`}
                  />
                ))}
              </div>
              <span className="home-roster-label">
                {agents.map((a) => `@${a.id}`).join(", ")} · {agents.length}{" "}
                {agents.length === 1 ? "agent" : "agents"} ready
              </span>
            </div>
          )}
          <p className="home-subtitle">
            Start a new run below or select a conversation from the sidebar.
          </p>
        </div>
      </div>
    );
  }

  let prevAgentId: string | null = null;

  return (
    <div className="transcript-scroll" aria-label="Channel transcript">
      <div className="transcript-column">
        {agents.length > 0 && (
          <div className="group-roster-bar" aria-label="Active agent group">
            <div className="group-roster-left">
              <div className="avatar-stack">
                {agents.slice(0, 6).map((agent) => (
                  <button
                    key={agent.id}
                    type="button"
                    className="avatar-stack-btn"
                    onClick={() => onSelectAgent?.(agent.id)}
                    title={`@${agent.id} · ${agent.model}`}
                    aria-label={`Inspect or mention @${agent.id}`}
                  >
                    <AgentAvatar
                      agentId={agent.id}
                      name={agent.name}
                      model={agent.model}
                      size="xs"
                    />
                  </button>
                ))}
              </div>
              <span className="group-roster-names">
                {agents.map((a) => `@${a.id}`).join(", ")}
                <span className="group-roster-count">
                  {" "}
                  · {agents.length} {agents.length === 1 ? "agent" : "agents"}
                </span>
              </span>
            </div>

            <div className="group-roster-right">
              {toolEventCount > 0 && (
                <span className="roster-meta-pill">
                  <Wrench size={11} aria-hidden="true" />
                  <span>{toolEventCount}</span>
                </span>
              )}
              {approvals.length > 0 && (
                <span className="roster-amber-pill">
                  {approvals.length} awaiting approval
                </span>
              )}
            </div>
          </div>
        )}

        {messages.length === 0 && approvals.length === 0 && (
          <div className="home-empty-state home-empty-state--compact">
            <p className="home-subtitle">No messages recorded in this channel yet.</p>
          </div>
        )}

        {messages.map((msg) => {
          const isToolMsg = msg.author_kind === "system" && msg.content.startsWith("[Tool:");
          if (isToolMsg) {
            return (
              <div key={msg.id} className="turn-tool-slot">
                <ToolMessageCard msg={msg} />
              </div>
            );
          }

          if (msg.author_kind === "human") {
            prevAgentId = null;
            return (
              <article key={msg.id} className="turn-human">
                <div className="turn-human-bubble">
                  <div className="turn-human-content">{msg.content}</div>
                  <div className="turn-human-meta">
                    <span>{msg.author_label}</span>
                    <time className="msg-time" dateTime={msg.created_at}>
                      {formatRelativeTime(msg.created_at)}
                    </time>
                  </div>
                </div>
              </article>
            );
          }

          if (msg.author_kind === "agent") {
            const agent = agentMap.get(msg.author_id);
            const taskOverride = msg.task_id ? taskModelMap.get(msg.task_id) : null;
            const effectiveModel = taskOverride || agent?.model || "";
            const isHandoff = prevAgentId !== null && prevAgentId !== msg.author_id;
            const replySource = isHandoff ? prevAgentId : null;
            prevAgentId = msg.author_id;

            return (
              <Fragment key={msg.id}>
                {isHandoff && (
                  <div className="handoff-divider" role="separator">
                    <span>Handoff → @{msg.author_id}</span>
                  </div>
                )}
                <article className="turn-agent">
                  <div className="turn-agent-gutter">
                    <AgentAvatar
                      agentId={msg.author_id}
                      name={agent?.name ?? msg.author_label}
                      model={effectiveModel}
                      size="md"
                    />
                  </div>
                  <div className="turn-agent-body">
                    <div className="turn-agent-header">
                      <div className="turn-agent-identity">
                        <span className="turn-agent-name">{msg.author_label}</span>
                        {agent?.role && (
                          <span className="turn-agent-role">· {agent.role}</span>
                        )}
                        {effectiveModel && (
                          <code className="turn-agent-model">{effectiveModel}</code>
                        )}
                      </div>
                      <time className="msg-time" dateTime={msg.created_at}>
                        {formatRelativeTime(msg.created_at)}
                      </time>
                    </div>
                    {replySource && (
                      <div className="turn-reply-ref">
                        <CornerDownRight size={11} aria-hidden="true" />
                        <span>replying to @{replySource}</span>
                      </div>
                    )}
                    <div className="turn-agent-content">{msg.content}</div>
                  </div>
                </article>
              </Fragment>
            );
          }

          return (
            <article key={msg.id} className="turn-system">
              <div className="turn-system-row">
                <span className="turn-system-label">{msg.author_label}</span>
                <span className="turn-system-text">{msg.content}</span>
                <time className="msg-time" dateTime={msg.created_at}>
                  {formatRelativeTime(msg.created_at)}
                </time>
              </div>
            </article>
          );
        })}

        {approvals.map((approval) => (
          <div key={approval.id} className="turn-approval-slot">
            <ApprovalCard approval={approval} onRespond={onRespondApproval} />
          </div>
        ))}

        <div ref={endRef} />
      </div>
    </div>
  );
}
