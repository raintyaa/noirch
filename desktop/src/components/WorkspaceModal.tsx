import { useEffect, useRef, useState } from "react";
import { FolderOpen, FolderPlus, Inbox, Search, X } from "lucide-react";
import type {
  InitWorkspaceRequest,
  InspectWorkspaceResponse,
  RecentWorkspace,
  WorkspaceLayout,
  WorkspaceTemplate,
} from "../api/types";
import { cleanDisplayPath } from "../utils/format";
import { useContainWheelScroll, useStopBackdropWheel } from "../utils/scroll";

export interface WorkspaceModalProps {
  open: boolean;
  activeWorkspacePath: string | null;
  isScratchActive?: boolean;
  activeOutputsDir?: string | null;
  recentWorkspaces: RecentWorkspace[];
  canBrowseNative: boolean;
  onClose: () => void;
  onPickFolder: () => Promise<string | null>;
  onInspectWorkspace: (path: string) => Promise<InspectWorkspaceResponse>;
  onOpenWorkspace: (path: string) => Promise<void>;
  onOpenScratch: () => Promise<void>;
  onInitWorkspace: (payload: InitWorkspaceRequest) => Promise<void>;
}

function basenameFromPath(rawPath: string): string {
  const cleaned = rawPath.trim().replace(/[\\/]+$/, "");
  if (!cleaned) {
    return "";
  }
  const parts = cleaned.split(/[\\/]/);
  return parts[parts.length - 1] ?? "";
}

export function WorkspaceModal({
  open,
  activeWorkspacePath,
  isScratchActive = false,
  activeOutputsDir = null,
  recentWorkspaces,
  canBrowseNative,
  onClose,
  onPickFolder,
  onInspectWorkspace,
  onOpenWorkspace,
  onOpenScratch,
  onInitWorkspace,
}: WorkspaceModalProps) {
  const [folderPath, setFolderPath] = useState("");
  const [inspection, setInspection] = useState<InspectWorkspaceResponse | null>(null);
  const [projectName, setProjectName] = useState("");
  const [template, setTemplate] = useState<WorkspaceTemplate>("coding");
  const [layout, setLayout] = useState<WorkspaceLayout>("hidden");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const backdropRef = useRef<HTMLDivElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const recentListRef = useRef<HTMLDivElement | null>(null);

  useStopBackdropWheel(backdropRef, open);
  useContainWheelScroll(panelRef, open);
  useContainWheelScroll(recentListRef, open && recentWorkspaces.length > 0);

  useEffect(() => {
    if (!open) {
      return;
    }
    setError(null);
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, busy, onClose]);

  if (!open) {
    return null;
  }

  const runInspect = async (targetPath: string) => {
    const cleaned = targetPath.trim();
    if (!cleaned) {
      setError("Enter or browse to a folder path first.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = await onInspectWorkspace(cleaned);
      setInspection(result);
      setFolderPath(result.path);
      if (!result.has_workspace) {
        setProjectName((prev) => prev.trim() || basenameFromPath(result.path));
      }
    } catch (err) {
      setInspection(null);
      setError(err instanceof Error ? err.message : "Failed to inspect folder.");
    } finally {
      setBusy(false);
    }
  };

  const handleBrowse = async () => {
    setError(null);
    try {
      const picked = await onPickFolder();
      if (!picked) {
        return;
      }
      setFolderPath(picked);
      setProjectName(basenameFromPath(picked));
      await runInspect(picked);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to open folder dialog.");
    }
  };

  const handleOpen = async (targetPath: string) => {
    setBusy(true);
    setError(null);
    try {
      await onOpenWorkspace(targetPath);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to open workspace.");
    } finally {
      setBusy(false);
    }
  };

  const handleOpenScratch = async () => {
    setBusy(true);
    setError(null);
    try {
      await onOpenScratch();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to switch to No Project.");
    } finally {
      setBusy(false);
    }
  };

  const handleInit = async () => {
    const targetPath = (inspection?.path ?? folderPath).trim();
    if (!targetPath) {
      setError("Select a folder path first.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onInitWorkspace({
        path: targetPath,
        name: projectName.trim() || null,
        template,
        layout,
        create_dir: true,
      });
      setInspection(null);
      setFolderPath("");
      setProjectName("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to initialize project.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      ref={backdropRef}
      className="modal-backdrop"
      role="presentation"
      onClick={() => {
        if (!busy) {
          onClose();
        }
      }}
    >
      <div
        ref={panelRef}
        className="modal-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="workspace-modal-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-header">
          <div>
            <h2 id="workspace-modal-title" className="modal-title">
              Projects &amp; Workspaces
            </h2>
            <p className="modal-subtitle">
              Open an existing project folder or initialize Noirch inside any directory.
            </p>
          </div>
          <button
            type="button"
            className="btn btn-sm"
            aria-label="Close projects dialog"
            disabled={busy}
            onClick={onClose}
          >
            <X size={14} />
          </button>
        </div>

        <div className="modal-section">
          <div className="modal-section-label">No Project (Scratchpad)</div>
          <div className="scratch-modal-card">
            <div className="recent-item-meta">
              <div className="recent-item-title">
                <Inbox size={14} aria-hidden="true" />
                <span>No Project</span>
                {isScratchActive && <span className="status-badge status-badge--green">active</span>}
              </div>
              <p className="scratch-modal-desc">
                Standalone conversations without linking a project folder. Approved artifacts are
                saved automatically under:
              </p>
              <span
                className="recent-item-path"
                title={
                  activeOutputsDir
                    ? cleanDisplayPath(activeOutputsDir)
                    : "%LOCALAPPDATA%\\noirch\\scratch\\outputs"
                }
              >
                {activeOutputsDir
                  ? cleanDisplayPath(activeOutputsDir)
                  : "%LOCALAPPDATA%\\noirch\\scratch\\outputs"}
              </span>
            </div>
            <button
              type="button"
              className="btn btn-sm"
              disabled={busy || isScratchActive}
              onClick={() => void handleOpenScratch()}
            >
              {isScratchActive ? "Active" : "Use No Project"}
            </button>
          </div>
        </div>

        <div className="modal-section">
          <div className="modal-section-label">Recent Projects ({recentWorkspaces.length})</div>
          {recentWorkspaces.length === 0 ? (
            <p className="muted-note">No recent projects recorded yet.</p>
          ) : (
            <div ref={recentListRef} className="recent-list">
              {recentWorkspaces.map((item) => {
                const displayPath = cleanDisplayPath(item.path);
                const isActive =
                  activeWorkspacePath !== null &&
                  displayPath.toLowerCase() === cleanDisplayPath(activeWorkspacePath).toLowerCase();
                return (
                  <div key={item.path} className="recent-item">
                    <div className="recent-item-meta">
                      <div className="recent-item-title">
                        <span>{item.name}</span>
                        {isActive && <span className="status-badge status-badge--green">active</span>}
                        {!item.exists && (
                          <span className="status-badge status-badge--red">missing</span>
                        )}
                      </div>
                      <span className="recent-item-path" title={displayPath}>
                        {displayPath}
                      </span>
                    </div>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={busy || !item.exists || isActive}
                      onClick={() => void handleOpen(item.path)}
                    >
                      {isActive ? "Open" : "Switch"}
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="modal-section">
          <div className="modal-section-label">Open or Create Project Folder</div>
          <div className="folder-picker-row">
            <input
              id="workspace-folder-input"
              className="text-input"
              type="text"
              value={folderPath}
              onChange={(e) => {
                setFolderPath(e.target.value);
                setInspection(null);
              }}
              placeholder="e.g. D:\Projects\my-app"
              aria-label="Project folder path"
              disabled={busy}
            />
            {canBrowseNative && (
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={() => void handleBrowse()}
              >
                <FolderOpen size={14} aria-hidden="true" />
                <span>Browse...</span>
              </button>
            )}
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy || !folderPath.trim()}
              onClick={() => void runInspect(folderPath)}
            >
              <Search size={14} aria-hidden="true" />
              <span>Check Folder</span>
            </button>
          </div>
          {!canBrowseNative && (
            <p className="muted-note">
              Running in browser mode — paste a local folder path or use noirch.exe for the native
              Windows folder dialog.
            </p>
          )}

          {error && (
            <div className="banner banner--error" style={{ margin: 0 }} role="alert">
              <span>{error}</span>
            </div>
          )}

          {inspection && inspection.has_workspace && !inspection.error && (
            <div className="inspect-result inspect-result--ready">
              <div>
                <strong>Existing workspace: {inspection.workspace_name}</strong>
                <div className="recent-item-path">{cleanDisplayPath(inspection.path)}</div>
              </div>
              <button
                type="button"
                className="btn btn-success"
                disabled={busy}
                onClick={() => void handleOpen(inspection.path)}
              >
                Open Workspace
              </button>
            </div>
          )}

          {inspection && inspection.has_workspace && inspection.error && (
            <div className="banner banner--amber" style={{ margin: 0 }} role="alert">
              <span>Invalid workspace config: {inspection.error}</span>
            </div>
          )}

          {inspection && !inspection.has_workspace && !inspection.error && (
            <div className="init-form">
              <div className="field-group">
                <label htmlFor="workspace-project-name">Project Name</label>
                <input
                  id="workspace-project-name"
                  className="text-input"
                  type="text"
                  value={projectName}
                  onChange={(e) => setProjectName(e.target.value)}
                  placeholder={basenameFromPath(inspection.path) || "my-project"}
                  disabled={busy}
                />
              </div>

              <div className="template-grid">
                <div className="field-group">
                  <label htmlFor="workspace-template-select">Team Template</label>
                  <select
                    id="workspace-template-select"
                    className="text-input"
                    value={template}
                    onChange={(e) => setTemplate(e.target.value as WorkspaceTemplate)}
                    disabled={busy}
                  >
                    <option value="coding">Coding Team (Architect + Reviewer)</option>
                    <option value="general">General Team (Strategist + Critic)</option>
                  </select>
                </div>

                <div className="field-group">
                  <label htmlFor="workspace-layout-select">Config Location</label>
                  <select
                    id="workspace-layout-select"
                    className="text-input"
                    value={layout}
                    onChange={(e) => setLayout(e.target.value as WorkspaceLayout)}
                    disabled={busy}
                  >
                    <option value="hidden">Hidden .noirch/ folder (Recommended)</option>
                    <option value="root">Workspace root workspace.yaml</option>
                  </select>
                </div>
              </div>

              <div className="init-actions">
                <span className="muted-note">
                  {inspection.exists
                    ? "Ready to initialize Noirch inside this existing folder."
                    : "Folder will be created automatically."}
                </span>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={busy}
                  onClick={() => void handleInit()}
                >
                  <FolderPlus size={14} aria-hidden="true" />
                  <span>{busy ? "Creating..." : "Create & Open Project"}</span>
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
