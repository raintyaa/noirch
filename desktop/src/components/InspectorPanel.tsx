import { useMemo, useState } from "react";
import { Bot, Check, Copy, FileCode2, ListTree, Play, Plus, Settings2, Square } from "lucide-react";
import type {
  ArtifactContentResponse,
  ArtifactSummary,
  TaskResponse,
  WorkspaceResponse,
} from "../api/types";
import { ModelPicker } from "./ModelPicker";
import { StatusBadge } from "./StatusBadge";

export type InspectorTab = "tasks" | "artifacts" | "agents";

export interface ChannelArtifactItem extends ArtifactSummary {
  taskId: string;
}

export interface SelectedArtifactState {
  taskId: string;
  artifact: ArtifactContentResponse;
}

export interface InspectorPanelProps {
  workspace: WorkspaceResponse | null;
  tasks: TaskResponse[];
  models: string[];
  artifacts: ChannelArtifactItem[];
  selectedArtifact: SelectedArtifactState | null;
  loadingArtifact: boolean;
  onResumeTask: (taskId: string) => Promise<void>;
  onCancelTask: (taskId: string) => Promise<void>;
  onOpenArtifact: (taskId: string, filename: string) => Promise<void>;
  onQuickChangeAgentModel: (agentId: string, model: string) => Promise<void>;
  onOpenStudio: (agentId?: string) => void;
}

interface OrderedTask {
  task: TaskResponse;
  depth: number;
}

function buildTaskTree(tasks: TaskResponse[]): OrderedTask[] {
  const byParent = new Map<string | null, TaskResponse[]>();
  const knownIds = new Set(tasks.map((t) => t.id));

  for (const task of tasks) {
    const key = task.parent_task_id && knownIds.has(task.parent_task_id)
      ? task.parent_task_id
      : null;
    const list = byParent.get(key) ?? [];
    list.push(task);
    byParent.set(key, list);
  }

  const ordered: OrderedTask[] = [];
  const visit = (parentId: string | null, depth: number) => {
    const children = byParent.get(parentId) ?? [];
    for (const child of children) {
      ordered.push({ task: child, depth });
      visit(child.id, depth + 1);
    }
  };
  visit(null, 0);
  return ordered;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  return `${(bytes / 1024).toFixed(1)} KB`;
}

function canResume(status: string): boolean {
  return status === "paused" || status === "waiting_approval";
}

function canCancel(status: string): boolean {
  return (
    status === "queued" ||
    status === "running" ||
    status === "paused" ||
    status === "waiting_approval"
  );
}

export function InspectorPanel({
  workspace,
  tasks,
  models,
  artifacts,
  selectedArtifact,
  loadingArtifact,
  onResumeTask,
  onCancelTask,
  onOpenArtifact,
  onQuickChangeAgentModel,
  onOpenStudio,
}: InspectorPanelProps) {
  const [activeTab, setActiveTab] = useState<InspectorTab>("tasks");
  const [busyTaskId, setBusyTaskId] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const orderedTasks = useMemo(() => buildTaskTree(tasks), [tasks]);

  const handleTaskAction = async (taskId: string, action: (id: string) => Promise<void>) => {
    setBusyTaskId(taskId);
    try {
      await action(taskId);
    } finally {
      setBusyTaskId(null);
    }
  };

  const handleCopyArtifact = async () => {
    if (!selectedArtifact) {
      return;
    }
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(selectedArtifact.artifact.content);
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1500);
      }
    } catch {
      // Clipboard API may be unavailable in restricted webviews.
    }
  };

  return (
    <aside className="inspector" aria-label="Workspace inspector">
      <div className="inspector-tabs" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "tasks"}
          className={`inspector-tab ${activeTab === "tasks" ? "inspector-tab--active" : ""}`}
          onClick={() => setActiveTab("tasks")}
        >
          <ListTree size={13} aria-hidden="true" />
          <span>Tasks</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "artifacts"}
          className={`inspector-tab ${activeTab === "artifacts" ? "inspector-tab--active" : ""}`}
          onClick={() => setActiveTab("artifacts")}
        >
          <FileCode2 size={13} aria-hidden="true" />
          <span>Artifacts</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "agents"}
          className={`inspector-tab ${activeTab === "agents" ? "inspector-tab--active" : ""}`}
          onClick={() => setActiveTab("agents")}
        >
          <Bot size={13} aria-hidden="true" />
          <span>Agents</span>
        </button>
      </div>

      <div className="inspector-body" role="tabpanel">
        {activeTab === "tasks" && (
          <>
            {orderedTasks.length === 0 ? (
              <p className="muted-note">No tasks in the selected channel.</p>
            ) : (
              orderedTasks.map(({ task, depth }) => (
                <div
                  key={task.id}
                  className={`task-node ${depth > 0 ? "task-node--child" : ""}`}
                >
                  <div className="task-node-top">
                    <span className="task-id" title={task.id}>
                      {task.id}
                    </span>
                    <StatusBadge status={task.status} />
                  </div>
                  <div className="task-node-meta">
                    <span>@{task.owner_agent_id}</span>
                    <span>turns: {task.turn_count}</span>
                    <span>hops: {task.hop_count}</span>
                    {task.attempts > 0 && <span>attempts: {task.attempts}</span>}
                    {task.model_override && (
                      <span className="task-override-tag" title="Per-task model override">
                        model: {task.model_override}
                      </span>
                    )}
                  </div>
                  {task.last_error && <div className="task-error">{task.last_error}</div>}
                  {(canResume(task.status) || canCancel(task.status)) && (
                    <div className="task-actions">
                      {canResume(task.status) && (
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          disabled={busyTaskId === task.id}
                          onClick={() => void handleTaskAction(task.id, onResumeTask)}
                        >
                          <Play size={11} aria-hidden="true" />
                          <span>Resume</span>
                        </button>
                      )}
                      {canCancel(task.status) && (
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          disabled={busyTaskId === task.id}
                          onClick={() => void handleTaskAction(task.id, onCancelTask)}
                        >
                          <Square size={11} aria-hidden="true" />
                          <span>Cancel</span>
                        </button>
                      )}
                    </div>
                  )}
                </div>
              ))
            )}
          </>
        )}

        {activeTab === "artifacts" && (
          <>
            {artifacts.length === 0 ? (
              <p className="muted-note">
                No approved artifacts saved yet for this channel.
              </p>
            ) : (
              artifacts.map((item) => {
                const isSelected =
                  selectedArtifact?.taskId === item.taskId &&
                  selectedArtifact.artifact.name === item.name;
                return (
                  <button
                    key={`${item.taskId}:${item.name}`}
                    type="button"
                    className={`artifact-item ${isSelected ? "artifact-item--active" : ""}`}
                    onClick={() => void onOpenArtifact(item.taskId, item.name)}
                  >
                    <span className="artifact-item-name" title={`${item.taskId}/${item.name}`}>
                      {item.name}
                    </span>
                    <span className="artifact-item-size">{formatBytes(item.size_bytes)}</span>
                  </button>
                );
              })
            )}

            {loadingArtifact && <p className="muted-note">Loading artifact...</p>}

            {selectedArtifact && !loadingArtifact && (
              <div className="artifact-viewer">
                <div className="artifact-viewer-header">
                  <span>{selectedArtifact.artifact.name}</span>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => void handleCopyArtifact()}
                  >
                    {copied ? <Check size={12} /> : <Copy size={12} />}
                    <span>{copied ? "Copied" : "Copy"}</span>
                  </button>
                </div>
                <pre className="artifact-code">{selectedArtifact.artifact.content}</pre>
              </div>
            )}
          </>
        )}

        {activeTab === "agents" && (
          <>
            {!workspace ? (
              <p className="muted-note">Connect to a Noirch server to inspect agents.</p>
            ) : (
              <>
                <div className="agent-studio-bar">
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => onOpenStudio()}
                  >
                    <Settings2 size={12} aria-hidden="true" />
                    <span>Open Studio</span>
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => onOpenStudio("__new__")}
                  >
                    <Plus size={12} aria-hidden="true" />
                    <span>Add Agent</span>
                  </button>
                </div>

                {workspace.agents.map((agent) => (
                  <div key={agent.id} className="agent-card">
                    <div className="agent-card-top">
                      <span className="agent-name">{agent.name}</span>
                      <div style={{ display: "flex", alignItems: "center", gap: 5 }}>
                        {agent.id === workspace.lead_agent_id && (
                          <StatusBadge status="lead" />
                        )}
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => onOpenStudio(agent.id)}
                        >
                          Edit
                        </button>
                      </div>
                    </div>
                    <span className="agent-role">
                      @{agent.id} · {agent.role}
                    </span>
                    <ModelPicker
                      ariaLabel={`Model for ${agent.id}`}
                      value={agent.model}
                      models={models}
                      compact
                      onChange={(nextModel) => {
                        if (nextModel && nextModel !== agent.model) {
                          void onQuickChangeAgentModel(agent.id, nextModel);
                        }
                      }}
                    />
                  </div>
                ))}

                <div className="policy-box">
                  <div className="policy-row">
                    <span>Approval gates</span>
                    <span>{workspace.approval_on.join(", ") || "none"}</span>
                  </div>
                  <div className="policy-row">
                    <span>Max turns / task</span>
                    <span>{workspace.max_turns_per_task}</span>
                  </div>
                  <div className="policy-row">
                    <span>Max hops / request</span>
                    <span>{workspace.max_hops_per_request}</span>
                  </div>
                  <div className="policy-row">
                    <span>Packet budget</span>
                    <span>{workspace.packet_char_budget} chars</span>
                  </div>
                  <div className="policy-row">
                    <span>Turn timeout</span>
                    <span>{workspace.turn_timeout_seconds}s</span>
                  </div>
                </div>
              </>
            )}
          </>
        )}
      </div>
    </aside>
  );
}
