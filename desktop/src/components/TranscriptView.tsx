import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import {
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Copy,
  CornerDownRight,
  FileCode2,
  Reply,
  Wrench,
  X,
  XCircle,
} from "lucide-react";
import type {
  AgentSummary,
  ApprovalResponse,
  ChannelUsageResponse,
  EventEnvelope,
  LiveStreamState,
  MessageResponse,
  QuotedReply,
  RespondApprovalRequest,
  TaskResponse,
  WorkspaceResponse,
} from "../api/types";
import {
  copyTextToClipboard,
  extractMessageImages,
  extractToolInspectedImage,
  formatAgentNickname,
  formatRelativeTime,
  parseHumanQuotedMessage,
  sanitizeStreamingPreview,
  stripMarkdownPreview,
} from "../utils/format";
import { AgentAvatar } from "./AgentAvatar";
import { ApprovalCard } from "./ApprovalCard";
import { NoirchMark } from "./ConnectionBar";
import { DiffViewer } from "./DiffViewer";
import { MarkdownContent } from "./MarkdownContent";

export interface TranscriptViewProps {
  workspace: WorkspaceResponse | null;
  tasks: TaskResponse[];
  messages: MessageResponse[];
  approvals: ApprovalResponse[];
  events?: EventEnvelope[];
  channelUsage?: ChannelUsageResponse | null;
  liveStream?: LiveStreamState | null;
  quotedReply?: QuotedReply | null;
  quotedApprovalId?: string | null;
  hasChannel: boolean;
  submitting?: boolean;
  onSelectAgent?: (agentId: string) => void;
  onOpenUsage?: () => void;
  onQuoteSelection?: (quote: QuotedReply) => void;
  onClearQuote?: () => void;
  resolveAttachmentUrl?: (relPath: string) => string;
  onRespondApproval: (approvalId: string, payload: RespondApprovalRequest) => Promise<void>;
}

interface ActiveActivity {
  key: string;
  agentId: string;
  model: string;
  roleName: string;
  statusText: string;
}

function describeToolActivity(tool: string, args: unknown): string {
  const argsObj =
    args && typeof args === "object" ? (args as Record<string, unknown>) : {};
  const pathVal = typeof argsObj.path === "string" ? argsObj.path : "";
  const shortPath = pathVal.length > 36 ? `…${pathVal.slice(-34)}` : pathVal;

  switch (tool) {
    case "read_file":
      return shortPath ? `Reading ${shortPath}…` : "Reading file…";
    case "list_dir":
    case "find_files":
      return "Exploring workspace files…";
    case "grep_search":
      return "Searching files…";
    case "edit_file":
    case "write_file":
      return shortPath ? `Editing ${shortPath}…` : "Editing file…";
    case "delete_file":
      return shortPath ? `Deleting ${shortPath}…` : "Deleting file…";
    case "run_command":
      return "Running shell command…";
    case "git_status":
    case "git_diff":
      return "Checking Git status…";
    case "read_skill": {
      const skillName = typeof argsObj.name === "string" ? argsObj.name : "";
      return skillName ? `Loading skill ${skillName}…` : "Loading skill…";
    }
    case "view_image":
      return shortPath ? `Inspecting image ${shortPath}…` : "Inspecting image…";
    default:
      return tool ? `Running ${tool}…` : "Running tool…";
  }
}

function computeActiveActivity(
  workspace: WorkspaceResponse | null,
  tasks: TaskResponse[],
  approvals: ApprovalResponse[],
  events: EventEnvelope[],
  submitting: boolean,
): ActiveActivity | null {
  const agents = workspace?.agents ?? [];
  const pendingTaskIds = new Set(approvals.map((a) => a.task_id));

  const runningTask = tasks.find(
    (t) => t.status === "running" && !pendingTaskIds.has(t.id),
  );
  const queuedTask = tasks.find(
    (t) => t.status === "queued" && !pendingTaskIds.has(t.id),
  );
  const activeTask = runningTask ?? queuedTask ?? null;

  if (!activeTask) {
    if (!submitting) {
      return null;
    }
    const lead =
      agents.find((a) => a.id === workspace?.lead_agent_id) ?? agents[0];
    return {
      key: "submitting",
      agentId: lead?.id ?? "agent",
      model: lead?.model ?? "",
      roleName: lead?.name ?? "Agent",
      statusText: "Sending request…",
    };
  }

  const agent = agents.find((a) => a.id === activeTask.owner_agent_id);
  const model = activeTask.model_override || agent?.model || "";
  const roleName = agent?.name ?? activeTask.owner_agent_id;

  if (activeTask.status === "queued") {
    return {
      key: `${activeTask.id}:queued`,
      agentId: activeTask.owner_agent_id,
      model,
      roleName,
      statusText: "Queued · preparing context…",
    };
  }

  // Inspect newest relevant events for this task in reverse chronological order.
  const taskEvents = events.filter((ev) => ev.task_id === activeTask.id);
  const latest = taskEvents[taskEvents.length - 1];
  let statusText = "Thinking…";
  let keySuffix = "thinking";

  if (latest) {
    if (latest.type === "tool_call_requested") {
      const toolName =
        typeof latest.payload.tool === "string" ? latest.payload.tool : "";
      statusText = describeToolActivity(toolName, latest.payload.args);
      keySuffix = `tool:${latest.seq}:${toolName}`;
    } else if (latest.type === "agent_thinking") {
      const reason =
        typeof latest.payload.reason === "string" ? latest.payload.reason : "";
      const turn =
        typeof latest.payload.turn === "number" ? latest.payload.turn : 0;
      if (reason === "repair_retry") {
        statusText = "Refining structured response (retry)…";
      } else if (turn > 1) {
        statusText = `Thinking (turn ${turn})…`;
      } else {
        statusText = "Thinking…";
      }
      keySuffix = `think:${latest.seq}`;
    } else if (latest.type === "tool_call_executed" || latest.type === "tool_call_denied") {
      statusText = "Processing tool output…";
      keySuffix = `posttool:${latest.seq}`;
    }
  }

  return {
    key: `${activeTask.id}:${keySuffix}`,
    agentId: activeTask.owner_agent_id,
    model,
    roleName,
    statusText,
  };
}

function ToolMessageCard({
  msg,
  resolveAttachmentUrl,
  onOpenImage,
}: {
  msg: MessageResponse;
  resolveAttachmentUrl?: (relPath: string) => string;
  onOpenImage?: (url: string, label: string) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const lines = msg.content.split(/\r?\n/);
  const headerLine = lines[0] ?? msg.content;
  const cleanHeader = headerLine.replace(/^\[Tool:\s*/, "").replace(/\]$/, "");
  const body = lines.slice(1).join("\n").trim();
  const inspectedImage = extractToolInspectedImage(msg.content);
  const inspectedUrl =
    inspectedImage && resolveAttachmentUrl ? resolveAttachmentUrl(inspectedImage) : null;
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
      {inspectedUrl && inspectedImage && (
        <div className="tool-image-preview">
          <button
            type="button"
            className="msg-image-btn"
            aria-label={`Preview ${inspectedImage}`}
            onClick={() => onOpenImage?.(inspectedUrl, inspectedImage)}
          >
            <img src={inspectedUrl} alt={inspectedImage} className="tool-image-thumb" />
          </button>
        </div>
      )}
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
  channelUsage = null,
  liveStream = null,
  quotedReply = null,
  quotedApprovalId = null,
  hasChannel,
  submitting = false,
  onSelectAgent,
  onOpenUsage,
  onQuoteSelection,
  onClearQuote,
  resolveAttachmentUrl,
  onRespondApproval,
}: TranscriptViewProps) {
  const stageRef = useRef<HTMLDivElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);
  const msgRefs = useRef<Map<string, HTMLElement>>(new Map());
  const copyTimerRef = useRef<number | null>(null);
  const highlightTimerRef = useRef<number | null>(null);

  const [copiedMsgId, setCopiedMsgId] = useState<string | null>(null);
  const [activeNavId, setActiveNavId] = useState<string | null>(null);
  const [highlightedMsgId, setHighlightedMsgId] = useState<string | null>(null);
  const [hoveredNavId, setHoveredNavId] = useState<string | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [lightboxImage, setLightboxImage] = useState<{ url: string; label: string } | null>(null);
  const [selectionAnchor, setSelectionAnchor] = useState<{
    authorId: string;
    authorLabel: string;
    text: string;
    top: number;
    left: number;
  } | null>(null);

  const agents = workspace?.agents ?? [];
  const workspaceDisplayName = workspace
    ? workspace.is_scratch
      ? "No Project"
      : workspace.name
    : "";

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

  const activeActivity = useMemo(
    () => computeActiveActivity(workspace, tasks, approvals, events, submitting),
    [workspace, tasks, approvals, events, submitting],
  );

  const streamingPreview = useMemo(
    () => (liveStream ? sanitizeStreamingPreview(liveStream.text) : ""),
    [liveStream],
  );
  const isDraftingLegacyJson = Boolean(
    liveStream && liveStream.text.trim().length > 0 && streamingPreview.length === 0,
  );
  const showLiveStream = Boolean(liveStream && streamingPreview.length > 0);

  const navigableMessages = useMemo(
    () =>
      messages.filter(
        (msg) => msg.author_kind === "human" || msg.author_kind === "agent",
      ),
    [messages],
  );

  const showMinimap = navigableMessages.length >= 2;

  useEffect(() => {
    if (!activeActivity) {
      setElapsedSeconds(0);
      return;
    }
    setElapsedSeconds(0);
    const timer = window.setInterval(() => {
      setElapsedSeconds((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [activeActivity?.key]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
      if (highlightTimerRef.current !== null) {
        window.clearTimeout(highlightTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    const node = endRef.current;
    if (node && typeof node.scrollIntoView === "function") {
      node.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [messages.length, approvals.length, Boolean(activeActivity), showLiveStream]);

  useEffect(() => {
    if (!showLiveStream) {
      return;
    }
    const container = scrollRef.current;
    const node = endRef.current;
    if (!container || !node || typeof node.scrollIntoView !== "function") {
      return;
    }
    const distanceToBottom =
      container.scrollHeight - container.scrollTop - container.clientHeight;
    if (distanceToBottom <= 140) {
      node.scrollIntoView({ behavior: "auto", block: "end" });
    }
  }, [showLiveStream, streamingPreview.length]);

  useEffect(() => {
    if (!showMinimap) {
      setActiveNavId(null);
      return;
    }
    setActiveNavId((prev) => {
      if (prev && navigableMessages.some((m) => m.id === prev)) {
        return prev;
      }
      return navigableMessages[navigableMessages.length - 1]?.id ?? null;
    });
  }, [showMinimap, navigableMessages]);

  useEffect(() => {
    const container = scrollRef.current;
    if (!container || !showMinimap) {
      return;
    }
    const updateActive = () => {
      const rect = container.getBoundingClientRect();
      const distanceToBottom =
        container.scrollHeight - container.scrollTop - container.clientHeight;
      if (distanceToBottom < 36) {
        const last = navigableMessages[navigableMessages.length - 1];
        if (last) {
          setActiveNavId(last.id);
        }
        return;
      }
      const anchorY = rect.top + Math.min(rect.height * 0.3, 180);
      let bestId = navigableMessages[0]?.id ?? null;
      let bestDist = Number.POSITIVE_INFINITY;
      for (const msg of navigableMessages) {
        const el = msgRefs.current.get(msg.id);
        if (!el) {
          continue;
        }
        const elRect = el.getBoundingClientRect();
        const dist = Math.abs(elRect.top - anchorY);
        if (dist < bestDist) {
          bestDist = dist;
          bestId = msg.id;
        }
      }
      if (bestId) {
        setActiveNavId(bestId);
      }
    };
    container.addEventListener("scroll", updateActive, { passive: true });
    return () => container.removeEventListener("scroll", updateActive);
  }, [showMinimap, navigableMessages]);

  const handleCopyMessage = async (msgId: string, content: string) => {
    const ok = await copyTextToClipboard(content);
    if (!ok) {
      return;
    }
    setCopiedMsgId(msgId);
    if (copyTimerRef.current !== null) {
      window.clearTimeout(copyTimerRef.current);
    }
    copyTimerRef.current = window.setTimeout(() => {
      setCopiedMsgId(null);
    }, 1600);
  };

  const handleJumpToMessage = (msgId: string) => {
    const el = msgRefs.current.get(msgId);
    if (!el) {
      return;
    }
    setActiveNavId(msgId);
    setHighlightedMsgId(msgId);
    if (typeof el.scrollIntoView === "function") {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    if (highlightTimerRef.current !== null) {
      window.clearTimeout(highlightTimerRef.current);
    }
    highlightTimerRef.current = window.setTimeout(() => {
      setHighlightedMsgId(null);
    }, 1400);
  };

  const setMessageRef = (msgId: string) => (el: HTMLElement | null) => {
    if (el) {
      msgRefs.current.set(msgId, el);
    } else {
      msgRefs.current.delete(msgId);
    }
  };

  useEffect(() => {
    const handleSelectionChange = () => {
      const sel = window.getSelection();
      if (!sel || sel.isCollapsed || !sel.toString().trim()) {
        setSelectionAnchor(null);
      }
    };
    document.addEventListener("selectionchange", handleSelectionChange);
    return () => document.removeEventListener("selectionchange", handleSelectionChange);
  }, []);

  useEffect(() => {
    const container = scrollRef.current;
    if (!container) {
      return;
    }
    const clearOnScroll = () => setSelectionAnchor(null);
    container.addEventListener("scroll", clearOnScroll, { passive: true });
    return () => container.removeEventListener("scroll", clearOnScroll);
  }, [hasChannel, messages.length, approvals.length]);

  useEffect(() => {
    if (!lightboxImage) {
      return;
    }
    const handleEsc = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setLightboxImage(null);
      }
    };
    window.addEventListener("keydown", handleEsc);
    return () => window.removeEventListener("keydown", handleEsc);
  }, [lightboxImage]);

  if (!hasChannel && messages.length === 0 && approvals.length === 0 && !activeActivity && !showLiveStream) {
    return (
      <div className="transcript-scroll transcript-scroll--empty">
        <div className="home-empty-state">
          <div className="home-mark-wrap">
            <NoirchMark size={30} />
          </div>
          <h1 className="home-heading">
            {workspace ? `Ready in ${workspaceDisplayName}` : "Noirch"}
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
  const activeNick = activeActivity
    ? formatAgentNickname(activeActivity.model, activeActivity.roleName)
    : null;
  const streamAgent = liveStream ? agentMap.get(liveStream.agent_id) : undefined;
  const streamRoleLabel = streamAgent?.name ?? liveStream?.agent_id ?? "Agent";
  const streamNick = liveStream
    ? formatAgentNickname(liveStream.model || streamAgent?.model || "", streamRoleLabel)
    : null;

  const updateSelectionPopover = () => {
    if (!onQuoteSelection) {
      return;
    }
    const stageEl = stageRef.current;
    const sel = window.getSelection();
    if (!stageEl || !sel || sel.isCollapsed || sel.rangeCount === 0) {
      setSelectionAnchor(null);
      return;
    }
    const text = sel.toString().trim();
    if (text.length < 2) {
      setSelectionAnchor(null);
      return;
    }
    const range = sel.getRangeAt(0);
    const ancestor = range.commonAncestorContainer;
    const el =
      ancestor.nodeType === Node.ELEMENT_NODE
        ? (ancestor as Element)
        : ancestor.parentElement;
    const quoteHost = el?.closest("[data-quote-author]") as HTMLElement | null;
    if (!quoteHost || !stageEl.contains(quoteHost)) {
      setSelectionAnchor(null);
      return;
    }
    const authorId = quoteHost.dataset.quoteAuthor ?? "";
    if (!authorId) {
      setSelectionAnchor(null);
      return;
    }
    const authorLabel = quoteHost.dataset.quoteLabel || `@${authorId}`;
    const stageRect = stageEl.getBoundingClientRect();
    const rawRect =
      typeof range.getBoundingClientRect === "function"
        ? range.getBoundingClientRect()
        : quoteHost.getBoundingClientRect();
    const rect =
      rawRect.width === 0 && rawRect.height === 0
        ? quoteHost.getBoundingClientRect()
        : rawRect;
    const rawLeft = rect.left - stageRect.left + rect.width / 2 - 42;
    const maxLeft = Math.max(12, stageRect.width - 104);
    const left = Math.min(Math.max(12, rawLeft), maxLeft);
    const aboveTop = rect.top - stageRect.top - 36;
    const top = aboveTop >= 8 ? aboveTop : Math.max(8, rect.bottom - stageRect.top + 8);
    setSelectionAnchor({ authorId, authorLabel, text, top, left });
  };

  return (
    <div ref={stageRef} className="transcript-stage">
      <div
        ref={scrollRef}
        className={`transcript-scroll ${showMinimap ? "transcript-scroll--with-minimap" : ""}`}
        aria-label="Channel transcript"
        onMouseUp={updateSelectionPopover}
        onKeyUp={updateSelectionPopover}
      >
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
                        active={activeActivity?.agentId === agent.id}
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
                {activeActivity && (
                  <span className="roster-live-pill" role="status" aria-live="polite">
                    <span className="typing-dots typing-dots--compact" aria-hidden="true">
                      <span />
                      <span />
                      <span />
                    </span>
                    <span>@{activeActivity.agentId}</span>
                  </span>
                )}
                {channelUsage && channelUsage.total_tokens > 0 && (
                  <button
                    type="button"
                    className="roster-meta-pill roster-meta-pill--btn"
                    onClick={() => onOpenUsage?.()}
                    title="Inspect token usage per model"
                  >
                    <span>
                      {channelUsage.total_tokens >= 1000
                        ? `${(channelUsage.total_tokens / 1000).toFixed(1)}k`
                        : channelUsage.total_tokens}
                      {channelUsage.has_estimated ? "~" : ""} tok
                    </span>
                  </button>
                )}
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

          {messages.length === 0 && approvals.length === 0 && !activeActivity && !showLiveStream && (
            <div className="home-empty-state home-empty-state--compact">
              <p className="home-subtitle">No messages recorded in this channel yet.</p>
            </div>
          )}

          {messages.map((msg) => {
            const isToolMsg = msg.author_kind === "system" && msg.content.startsWith("[Tool:");
            if (isToolMsg) {
              return (
                <div key={msg.id} className="turn-tool-slot">
                  <ToolMessageCard
                    msg={msg}
                    resolveAttachmentUrl={resolveAttachmentUrl}
                    onOpenImage={(url, label) => setLightboxImage({ url, label })}
                  />
                </div>
              );
            }

            if (msg.author_kind === "human") {
              prevAgentId = null;
              const highlighted = highlightedMsgId === msg.id;
              const { text: textWithoutImages, images: attachedImages } = extractMessageImages(
                msg.content,
              );
              const parsedQuote = parseHumanQuotedMessage(textWithoutImages);
              return (
                <article
                  key={msg.id}
                  ref={setMessageRef(msg.id)}
                  data-message-id={msg.id}
                  className={`turn-human ${highlighted ? "turn-jump-highlight" : ""}`}
                >
                  <div className="turn-human-bubble">
                    {attachedImages.length > 0 && resolveAttachmentUrl && (
                      <div className="msg-image-grid">
                        {attachedImages.map((imgPath) => {
                          const url = resolveAttachmentUrl(imgPath);
                          return (
                            <button
                              key={imgPath}
                              type="button"
                              className="msg-image-btn"
                              aria-label={`Preview ${imgPath}`}
                              onClick={() => setLightboxImage({ url, label: imgPath })}
                            >
                              <img src={url} alt={imgPath} className="msg-image-thumb" />
                            </button>
                          );
                        })}
                      </div>
                    )}
                    {parsedQuote ? (
                      <>
                        <div className="turn-human-quote">
                          {parsedQuote.quoteAuthor && (
                            <span className="turn-human-quote-author">
                              @{parsedQuote.quoteAuthor}
                            </span>
                          )}
                          <span className="turn-human-quote-text">{parsedQuote.quoteText}</span>
                        </div>
                        {parsedQuote.body && (
                          <div className="turn-human-content">{parsedQuote.body}</div>
                        )}
                      </>
                    ) : textWithoutImages ? (
                      <div className="turn-human-content">{textWithoutImages}</div>
                    ) : null}
                    <div className="turn-human-meta">
                      <span>You</span>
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
              const roleLabel = agent?.name ?? msg.author_label.replace(/^\[|\]$/g, "");
              const nick = formatAgentNickname(effectiveModel, roleLabel);
              const isHandoff = prevAgentId !== null && prevAgentId !== msg.author_id;
              const replySource = isHandoff ? prevAgentId : null;
              const isCopied = copiedMsgId === msg.id;
              const highlighted = highlightedMsgId === msg.id;
              prevAgentId = msg.author_id;

              return (
                <Fragment key={msg.id}>
                  {isHandoff && (
                    <div className="handoff-divider" role="separator">
                      <span>Handoff → @{msg.author_id}</span>
                    </div>
                  )}
                  <article
                    ref={setMessageRef(msg.id)}
                    data-message-id={msg.id}
                    className={`turn-agent ${highlighted ? "turn-jump-highlight" : ""}`}
                  >
                    <div className="turn-agent-gutter">
                      <AgentAvatar
                        agentId={msg.author_id}
                        name={roleLabel}
                        model={effectiveModel}
                        size="md"
                      />
                    </div>
                    <div className="turn-agent-body">
                      <div className="turn-agent-header">
                        <div
                          className="turn-agent-identity"
                          title={[effectiveModel, agent?.role].filter(Boolean).join(" · ")}
                        >
                          <span className="turn-agent-name">
                            {nick.modelLabel ? (
                              <>
                                <span className="turn-agent-model-name">{nick.modelLabel}</span>{" "}
                                <span className="turn-agent-role-tag">[{nick.roleTag}]</span>
                              </>
                            ) : (
                              nick.roleTag
                            )}
                          </span>
                          <span className="turn-agent-handle">@{msg.author_id}</span>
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
                      <div
                        className="turn-agent-content"
                        data-quote-author={msg.author_id}
                        data-quote-label={nick.full}
                      >
                        <MarkdownContent content={msg.content} />
                      </div>
                      <div className="turn-agent-footer">
                        <button
                          type="button"
                          className={`msg-copy-btn ${isCopied ? "msg-copy-btn--copied" : ""}`}
                          onClick={() => void handleCopyMessage(msg.id, msg.content)}
                          aria-label={`Copy reply from ${nick.full}`}
                          title="Copy raw reply"
                        >
                          {isCopied ? (
                            <Check size={12} aria-hidden="true" />
                          ) : (
                            <Copy size={12} aria-hidden="true" />
                          )}
                          <span>{isCopied ? "Copied" : "Copy"}</span>
                        </button>
                      </div>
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
              <ApprovalCard
                approval={approval}
                quotedReply={quotedApprovalId === approval.id ? quotedReply : null}
                onClearQuote={onClearQuote}
                onRespond={onRespondApproval}
              />
            </div>
          ))}

          {showLiveStream && liveStream && streamNick ? (
            <article
              className="turn-agent turn-agent--streaming"
              role="status"
              aria-live="polite"
            >
              <div className="turn-agent-gutter">
                <AgentAvatar
                  agentId={liveStream.agent_id}
                  name={streamRoleLabel}
                  model={liveStream.model || streamAgent?.model || ""}
                  active
                  size="md"
                />
              </div>
              <div className="turn-agent-body">
                <div className="turn-agent-header">
                  <div className="turn-agent-identity">
                    <span className="turn-agent-name">
                      {streamNick.modelLabel ? (
                        <>
                          <span className="turn-agent-model-name">{streamNick.modelLabel}</span>{" "}
                          <span className="turn-agent-role-tag">[{streamNick.roleTag}]</span>
                        </>
                      ) : (
                        streamNick.roleTag
                      )}
                    </span>
                    <span className="turn-agent-handle">@{liveStream.agent_id}</span>
                    <span className="streaming-pill">
                      <span className="streaming-pill-dot" aria-hidden="true" />
                      Streaming…
                    </span>
                  </div>
                </div>
                <div className="turn-agent-content turn-agent-content--streaming">
                  <MarkdownContent content={streamingPreview} />
                  <span className="streaming-cursor" aria-hidden="true" />
                </div>
              </div>
            </article>
          ) : activeActivity && activeNick ? (
            <article className="turn-activity" role="status" aria-live="polite">
              <div className="turn-agent-gutter">
                <AgentAvatar
                  agentId={activeActivity.agentId}
                  name={activeActivity.roleName}
                  model={activeActivity.model}
                  active
                  size="md"
                />
              </div>
              <div className="turn-activity-body">
                <div className="turn-agent-identity">
                  <span className="turn-agent-name">
                    {activeNick.modelLabel ? (
                      <>
                        <span className="turn-agent-model-name">{activeNick.modelLabel}</span>{" "}
                        <span className="turn-agent-role-tag">[{activeNick.roleTag}]</span>
                      </>
                    ) : (
                      activeNick.roleTag
                    )}
                  </span>
                  <span className="turn-agent-handle">@{activeActivity.agentId}</span>
                </div>
                <div className="turn-activity-status-row">
                  <span className="typing-dots" aria-hidden="true">
                    <span />
                    <span />
                    <span />
                  </span>
                  <span className="turn-activity-status">
                    {isDraftingLegacyJson ? "Drafting response…" : activeActivity.statusText}
                  </span>
                  {elapsedSeconds >= 1 && (
                    <span className="turn-activity-elapsed">· {elapsedSeconds}s</span>
                  )}
                </div>
              </div>
            </article>
          ) : null}

          <div ref={endRef} />
        </div>
      </div>

      {selectionAnchor && onQuoteSelection && (
        <div
          className="selection-reply-popover"
          role="toolbar"
          aria-label="Reply to selected text"
          style={{ top: selectionAnchor.top, left: selectionAnchor.left }}
        >
          <button
            type="button"
            className="selection-reply-btn"
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => {
              onQuoteSelection({
                authorId: selectionAnchor.authorId,
                authorLabel: selectionAnchor.authorLabel,
                text: selectionAnchor.text,
              });
              window.getSelection()?.removeAllRanges();
              setSelectionAnchor(null);
            }}
          >
            <Reply size={12} aria-hidden="true" />
            <span>Reply</span>
          </button>
        </div>
      )}

      {lightboxImage && (
        <div
          className="image-lightbox"
          role="dialog"
          aria-modal="true"
          aria-label="Image preview"
          onClick={() => setLightboxImage(null)}
        >
          <div className="image-lightbox-inner" onClick={(e) => e.stopPropagation()}>
            <div className="image-lightbox-head">
              <span className="image-lightbox-title">{lightboxImage.label}</span>
              <button
                type="button"
                className="icon-btn icon-btn--xs"
                aria-label="Close image preview"
                onClick={() => setLightboxImage(null)}
              >
                <X size={14} aria-hidden="true" />
              </button>
            </div>
            <img
              src={lightboxImage.url}
              alt={lightboxImage.label}
              className="image-lightbox-img"
            />
          </div>
        </div>
      )}

      {showMinimap && (
        <nav className="transcript-minimap" aria-label="Message navigator">
          {navigableMessages.map((msg) => {
            const isHuman = msg.author_kind === "human";
            const isActive = msg.id === activeNavId;
            const agent = !isHuman ? agentMap.get(msg.author_id) : undefined;
            const taskOverride = !isHuman && msg.task_id ? taskModelMap.get(msg.task_id) : null;
            const effectiveModel = taskOverride || agent?.model || "";
            const sender = isHuman
              ? "You"
              : formatAgentNickname(effectiveModel, agent?.name ?? msg.author_id).full;
            const preview = stripMarkdownPreview(msg.content);

            return (
              <button
                key={msg.id}
                type="button"
                className={`minimap-item ${isActive ? "minimap-item--active" : ""}`}
                onClick={() => handleJumpToMessage(msg.id)}
                onMouseEnter={() => setHoveredNavId(msg.id)}
                onMouseLeave={() => setHoveredNavId((prev) => (prev === msg.id ? null : prev))}
                onFocus={() => setHoveredNavId(msg.id)}
                onBlur={() => setHoveredNavId((prev) => (prev === msg.id ? null : prev))}
                aria-label={`Jump to ${sender}: ${preview}`}
                aria-current={isActive ? "location" : undefined}
              >
                <span
                  className={isHuman ? "minimap-mark minimap-mark--human" : "minimap-mark minimap-mark--agent"}
                  aria-hidden="true"
                />
                {hoveredNavId === msg.id && (
                  <span className="minimap-tooltip" role="tooltip">
                    <span className="minimap-tooltip-top">
                      <strong>{sender}</strong>
                      <span>{formatRelativeTime(msg.created_at)}</span>
                    </span>
                    <span className="minimap-tooltip-preview">{preview}</span>
                  </span>
                )}
              </button>
            );
          })}
        </nav>
      )}
    </div>
  );
}
