import { useEffect, useMemo, useState } from "react";
import {
  ArrowUp,
  Check,
  Copy,
  FileCode2,
  Folder,
  Play,
  Plus,
  RefreshCw,
  Settings2,
  Square,
} from "lucide-react";
import type {
  ArtifactContentResponse,
  ArtifactSummary,
  ChannelUsageResponse,
  GitStatusResponse,
  ProjectFileContentResponse,
  ProjectFileEntry,
  TaskResponse,
  WorkspaceResponse,
} from "../api/types";
import { formatModelDisplayName } from "../utils/format";
import { AgentAvatar } from "./AgentAvatar";
import { DiffViewer } from "./DiffViewer";
import { ModelPicker } from "./ModelPicker";
import { StatusBadge } from "./StatusBadge";

export type InspectorTab = "tasks" | "files" | "git" | "artifacts" | "agents" | "usage";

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
  currentFilesPath: string;
  projectFiles: ProjectFileEntry[];
  selectedProjectFile: ProjectFileContentResponse | null;
  loadingProjectFile: boolean;
  gitStatus: GitStatusResponse | null;
  channelUsage?: ChannelUsageResponse | null;
  activeTab: InspectorTab;
  onTabChange: (tab: InspectorTab) => void;
  onBrowseFiles: (path: string) => Promise<void>;
  onOpenProjectFile: (path: string) => Promise<void>;
  onRefreshGit: () => Promise<void>;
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

interface GitFileLine {
  code: string;
  path: string;
}

function buildTaskTree(tasks: TaskResponse[]): OrderedTask[] {
  const byParent = new Map<string | null, TaskResponse[]>();
  const knownIds = new Set(tasks.map((t) => t.id));

  for (const task of tasks) {
    const key =
      task.parent_task_id && knownIds.has(task.parent_task_id) ? task.parent_task_id : null;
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

function parseGitStatusLines(statusText: string | undefined): GitFileLine[] {
  if (!statusText) {
    return [];
  }
  const results: GitFileLine[] = [];
  for (const rawLine of statusText.split(/\r?\n/)) {
    const trimmed = rawLine.trim();
    if (!trimmed || trimmed.startsWith("##")) {
      continue;
    }
    const match = /^([MADRCU?]{1,2})\s+(.+)$/.exec(trimmed);
    if (match) {
      results.push({ code: match[1].trim() || "M", path: match[2].trim() });
    }
  }
  return results;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  return `${(bytes / 1024).toFixed(1)} KB`;
}

function parentPath(relPath: string): string {
  if (!relPath || relPath === ".") {
    return ".";
  }
  const parts = relPath.split("/").filter(Boolean);
  parts.pop();
  return parts.length > 0 ? parts.join("/") : ".";
}

function formatCompactNumber(val: number): string {
  if (val >= 1_000_000) {
    return `${(val / 1_000_000).toFixed(2)}M`;
  }
  if (val >= 1_000) {
    return `${(val / 1_000).toFixed(1)}k`;
  }
  return String(val);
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
  currentFilesPath,
  projectFiles,
  selectedProjectFile,
  loadingProjectFile,
  gitStatus,
  channelUsage = null,
  activeTab,
  onTabChange,
  onBrowseFiles,
  onOpenProjectFile,
  onRefreshGit,
  onResumeTask,
  onCancelTask,
  onOpenArtifact,
  onQuickChangeAgentModel,
  onOpenStudio,
}: InspectorPanelProps) {
  const [busyTaskId, setBusyTaskId] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const isGitRepo = Boolean(workspace?.is_git_repo);
  const orderedTasks = useMemo(() => buildTaskTree(tasks), [tasks]);
  const gitFileLines = useMemo(
    () => (isGitRepo ? parseGitStatusLines(gitStatus?.status) : []),
    [isGitRepo, gitStatus?.status],
  );

  // If workspace switches from Git to non-Git while on Git tab, fall back cleanly to Agents.
  useEffect(() => {
    if (!isGitRepo && activeTab === "git") {
      onTabChange("agents");
    }
  }, [isGitRepo, activeTab, onTabChange]);

  const handleTaskAction = async (taskId: string, action: (id: string) => Promise<void>) => {
    setBusyTaskId(taskId);
    try {
      await action(taskId);
    } finally {
      setBusyTaskId(null);
    }
  };

  const handleCopyText = async (text: string) => {
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(text);
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1500);
      }
    } catch {
      // Clipboard API may be unavailable in restricted webviews.
    }
  };

  const handleSelectFilesTab = () => {
    onTabChange("files");
    void onBrowseFiles(currentFilesPath || ".");
  };

  const handleSelectGitTab = () => {
    onTabChange("git");
    void onRefreshGit();
  };

  return (
    <aside className="inspector" aria-label="Workspace inspector">
      <div
        className={`inspector-tabs ${isGitRepo ? "inspector-tabs--six" : "inspector-tabs--five"}`}
        role="tablist"
      >
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "tasks"}
          className={`inspector-tab ${activeTab === "tasks" ? "inspector-tab--active" : ""}`}
          onClick={() => onTabChange("tasks")}
        >
          Tasks
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "files"}
          className={`inspector-tab ${activeTab === "files" ? "inspector-tab--active" : ""}`}
          onClick={handleSelectFilesTab}
        >
          Files
        </button>
        {isGitRepo && (
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "git"}
            className={`inspector-tab ${activeTab === "git" ? "inspector-tab--active" : ""}`}
            onClick={handleSelectGitTab}
          >
            Git
          </button>
        )}
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "artifacts"}
          className={`inspector-tab ${activeTab === "artifacts" ? "inspector-tab--active" : ""}`}
          onClick={() => onTabChange("artifacts")}
        >
          Artifacts
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "agents"}
          className={`inspector-tab ${activeTab === "agents" ? "inspector-tab--active" : ""}`}
          onClick={() => onTabChange("agents")}
        >
          Agents
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "usage"}
          className={`inspector-tab ${activeTab === "usage" ? "inspector-tab--active" : ""}`}
          onClick={() => onTabChange("usage")}
        >
          Usage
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
                        {task.model_override}
                      </span>
                    )}
                  </div>
                  {task.last_error && <div className="task-error">{task.last_error}</div>}
                  {(canResume(task.status) || canCancel(task.status)) && (
                    <div className="task-actions">
                      {canResume(task.status) && (
                        <button
                          type="button"
                          className="btn btn-alabaster btn-sm"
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

        {activeTab === "files" && (
          <div className="file-browser">
            <div className="file-browser-bar">
              <button
                type="button"
                className="btn btn-sm"
                aria-label="Go up directory"
                disabled={currentFilesPath === "."}
                onClick={() => void onBrowseFiles(parentPath(currentFilesPath))}
              >
                <ArrowUp size={12} />
              </button>
              <div className="file-breadcrumb" title={currentFilesPath}>
                /{currentFilesPath === "." ? "" : currentFilesPath}
              </div>
              <button
                type="button"
                className="btn btn-sm"
                aria-label="Refresh files"
                onClick={() => void onBrowseFiles(currentFilesPath || ".")}
              >
                <RefreshCw size={12} />
              </button>
            </div>

            {projectFiles.length === 0 ? (
              <p className="muted-note">Empty folder.</p>
            ) : (
              <div className="file-list">
                {projectFiles.map((entry) => {
                  const active = selectedProjectFile?.path === entry.path;
                  return (
                    <button
                      key={entry.path}
                      type="button"
                      className={`artifact-item ${active ? "artifact-item--active" : ""}`}
                      onClick={() => {
                        if (entry.kind === "dir") {
                          void onBrowseFiles(entry.path);
                        } else {
                          void onOpenProjectFile(entry.path);
                        }
                      }}
                    >
                      <span className="file-item-label">
                        {entry.kind === "dir" ? (
                          <Folder size={13} className="file-icon--folder" aria-hidden="true" />
                        ) : (
                          <FileCode2 size={13} className="file-icon--file" aria-hidden="true" />
                        )}
                        <span className="artifact-item-name">{entry.name}</span>
                      </span>
                      <span className="artifact-item-size">
                        {entry.kind === "dir" ? "dir" : formatBytes(entry.size_bytes)}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}

            {loadingProjectFile && <p className="muted-note">Loading file…</p>}

            {selectedProjectFile && !loadingProjectFile && (
              <div className="artifact-viewer">
                <div className="artifact-viewer-header">
                  <span title={selectedProjectFile.path}>{selectedProjectFile.path}</span>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => void handleCopyText(selectedProjectFile.content)}
                  >
                    {copied ? <Check size={12} /> : <Copy size={12} />}
                    <span>{copied ? "Copied" : "Copy"}</span>
                  </button>
                </div>
                <pre className="artifact-code">{selectedProjectFile.content}</pre>
              </div>
            )}
          </div>
        )}

        {activeTab === "git" && isGitRepo && (
          <div className="git-changes-view">
            <div className="file-browser-bar">
              <span className="git-branch-label">
                {workspace?.git_branch ?? "HEAD"}
              </span>
              <button
                type="button"
                className="btn btn-sm"
                aria-label="Refresh git status"
                onClick={() => void onRefreshGit()}
              >
                <RefreshCw size={12} />
                <span>Refresh</span>
              </button>
            </div>

            {!gitStatus ? (
              <p className="muted-note">Loading git status…</p>
            ) : (
              <>
                {gitFileLines.length > 0 ? (
                  <div className="git-file-list">
                    {gitFileLines.map((item) => (
                      <div key={`${item.code}-${item.path}`} className="git-file-row">
                        <span className="git-file-path" title={item.path}>
                          {item.path}
                        </span>
                        <span className="git-file-code">{item.code}</span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="muted-note">Working tree clean.</p>
                )}

                {gitStatus.diff && <DiffViewer diff={gitStatus.diff} />}
              </>
            )}
          </div>
        )}

        {activeTab === "artifacts" && (
          <>
            {workspace?.outputs_dir && (
              <div className="artifact-storage-path" title={workspace.outputs_dir}>
                <span className="artifact-storage-label">Artifacts folder:</span>
                <span className="artifact-storage-value">{workspace.outputs_dir}</span>
              </div>
            )}

            {artifacts.length === 0 ? (
              <p className="muted-note">No approved artifacts saved yet for this channel.</p>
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

            {loadingArtifact && <p className="muted-note">Loading artifact…</p>}

            {selectedArtifact && !loadingArtifact && (
              <div className="artifact-viewer">
                <div className="artifact-viewer-header">
                  <span>{selectedArtifact.artifact.name}</span>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => void handleCopyText(selectedArtifact.artifact.content)}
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
                <div className="inspector-agent-list">
                  {workspace.agents.map((agent) => (
                    <div key={agent.id} className="agent-card">
                      <div className="agent-card-top">
                        <div className="agent-card-identity">
                          <AgentAvatar
                            agentId={agent.id}
                            name={agent.name}
                            model={agent.model}
                            size="sm"
                          />
                          <div className="agent-card-labels">
                            <span className="agent-name">@{agent.id}</span>
                            <span className="agent-role">{agent.role}</span>
                          </div>
                        </div>
                        <div className="agent-card-actions">
                          {agent.id === workspace.lead_agent_id && (
                            <span className="agent-lead-tag">lead</span>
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
                      <ModelPicker
                        ariaLabel={`Model for ${agent.id}`}
                        value={agent.model}
                        models={models}
                        compact
                        placement="bottom"
                        onChange={(nextModel) => {
                          if (nextModel && nextModel !== agent.model) {
                            void onQuickChangeAgentModel(agent.id, nextModel);
                          }
                        }}
                      />
                    </div>
                  ))}
                </div>

                <div className="agent-studio-bar">
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => onOpenStudio("__new__")}
                  >
                    <Plus size={12} aria-hidden="true" />
                    <span>Add Agent</span>
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => onOpenStudio()}
                  >
                    <Settings2 size={12} aria-hidden="true" />
                    <span>Studio</span>
                  </button>
                </div>

                {isGitRepo && (
                  <section className="git-summary-section" aria-label="Git changes summary">
                    <div className="git-summary-header">
                      <span>Git Changes</span>
                      <button
                        type="button"
                        className="git-summary-link"
                        onClick={handleSelectGitTab}
                      >
                        View diff
                      </button>
                    </div>
                    {gitFileLines.length === 0 ? (
                      <p className="muted-note">Clean working tree.</p>
                    ) : (
                      <div className="git-file-list">
                        {gitFileLines.slice(0, 6).map((item) => (
                          <button
                            key={`${item.code}-${item.path}`}
                            type="button"
                            className="git-file-row git-file-row--interactive"
                            onClick={handleSelectGitTab}
                          >
                            <span className="git-file-path" title={item.path}>
                              {item.path}
                            </span>
                            <span className="git-file-code">{item.code}</span>
                          </button>
                        ))}
                      </div>
                    )}
                  </section>
                )}
              </>
            )}
          </>
        )}

        {activeTab === "usage" && (
          <div className="usage-panel">
            {!channelUsage || channelUsage.total_turns === 0 ? (
              <p className="muted-note">
                No token usage recorded for this channel yet. Start a run to track per-model
                consumption live.
              </p>
            ) : (
              <>
                <div className="usage-summary-grid">
                  <div className="usage-stat-card">
                    <span className="usage-stat-label">Total Tokens</span>
                    <strong className="usage-stat-value">
                      {formatCompactNumber(channelUsage.total_tokens)}
                      {channelUsage.has_estimated ? "~" : ""}
                    </strong>
                  </div>
                  <div className="usage-stat-card">
                    <span className="usage-stat-label">Turns</span>
                    <strong className="usage-stat-value">{channelUsage.total_turns}</strong>
                  </div>
                  <div className="usage-stat-card">
                    <span className="usage-stat-label">Input</span>
                    <strong className="usage-stat-value">
                      {formatCompactNumber(channelUsage.prompt_tokens)}
                    </strong>
                  </div>
                  <div className="usage-stat-card">
                    <span className="usage-stat-label">Output</span>
                    <strong className="usage-stat-value">
                      {formatCompactNumber(channelUsage.completion_tokens)}
                    </strong>
                  </div>
                </div>

                {channelUsage.packet_char_budget > 0 && (
                  <div className="usage-context-box">
                    <div className="usage-context-head">
                      <span>Last Context Packet</span>
                      <span className="usage-mono">
                        {formatCompactNumber(channelUsage.last_context_chars)} /{" "}
                        {formatCompactNumber(channelUsage.packet_char_budget)} chars
                      </span>
                    </div>
                    <div className="usage-bar-track">
                      <div
                        className="usage-bar-fill"
                        style={{
                          width: `${Math.min(
                            100,
                            Math.round(
                              (channelUsage.last_context_chars / channelUsage.packet_char_budget) *
                                100,
                            ),
                          )}%`,
                        }}
                      />
                    </div>
                  </div>
                )}

                <div className="usage-model-list">
                  <div className="library-section-label">By Model</div>
                  {channelUsage.models.map((entry) => {
                    const pct =
                      channelUsage.total_tokens > 0
                        ? Math.max(
                            4,
                            Math.round((entry.total_tokens / channelUsage.total_tokens) * 100),
                          )
                        : 0;
                    return (
                      <div key={entry.model} className="usage-model-card">
                        <div className="usage-model-top">
                          <div className="usage-model-id">
                            <AgentAvatar
                              agentId={entry.model}
                              model={entry.model}
                              size="xs"
                            />
                            <div className="usage-model-names">
                              <span className="usage-model-label">
                                {formatModelDisplayName(entry.model)}
                              </span>
                              <span className="usage-mono">{entry.model}</span>
                            </div>
                          </div>
                          <span className="usage-model-total">
                            {formatCompactNumber(entry.total_tokens)}
                            {entry.estimated ? "~" : ""} tok
                          </span>
                        </div>
                        <div className="usage-model-meta">
                          <span>{entry.turns} {entry.turns === 1 ? "turn" : "turns"}</span>
                          <span>
                            in {formatCompactNumber(entry.prompt_tokens)} · out{" "}
                            {formatCompactNumber(entry.completion_tokens)}
                          </span>
                          {entry.estimated && <span className="usage-est-tag">est</span>}
                        </div>
                        <div className="usage-bar-track">
                          <div className="usage-bar-fill" style={{ width: `${pct}%` }} />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
