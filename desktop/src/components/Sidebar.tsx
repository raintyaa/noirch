import { type RefObject, useMemo, useState } from "react";
import {
  Check,
  ChevronDown,
  ChevronRight,
  Folder,
  FolderOpen,
  FolderPlus,
  Inbox,
  Pin,
  Plus,
  Search,
  Settings2,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import type { ChannelSummary, RecentWorkspace, WorkspaceResponse } from "../api/types";
import { cleanDisplayPath, formatRelativeTime } from "../utils/format";

export interface SidebarProps {
  workspace: WorkspaceResponse | null;
  recentWorkspaces: RecentWorkspace[];
  channels: ChannelSummary[];
  selectedChannelId: string | null;
  pinnedChannelIds: string[];
  checkingModels: boolean;
  searchInputRef?: RefObject<HTMLInputElement | null>;
  onSelectChannel: (channelId: string) => void;
  onTogglePinChannel: (channelId: string) => void;
  onDeleteChannel: (channelId: string) => Promise<void>;
  onNewRun: () => void;
  onSwitchToScratch: () => void;
  onNewNoProjectRun: () => void;
  onOpenWorkspaceModal: () => void;
  onSwitchWorkspace: (path: string) => void;
  onOpenStudio: () => void;
  onCheckModels: () => void;
}

function samePath(a: string, b: string): boolean {
  return cleanDisplayPath(a).replace(/\\/g, "/").toLowerCase() ===
    cleanDisplayPath(b).replace(/\\/g, "/").toLowerCase();
}

export function Sidebar({
  workspace,
  recentWorkspaces,
  channels,
  selectedChannelId,
  pinnedChannelIds,
  checkingModels,
  searchInputRef,
  onSelectChannel,
  onTogglePinChannel,
  onDeleteChannel,
  onNewRun,
  onSwitchToScratch,
  onNewNoProjectRun,
  onOpenWorkspaceModal,
  onSwitchWorkspace,
  onOpenStudio,
  onCheckModels,
}: SidebarProps) {
  const [query, setQuery] = useState("");
  const [scratchExpanded, setScratchExpanded] = useState(true);
  const [activeProjectExpanded, setActiveProjectExpanded] = useState(true);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const isScratchActive = Boolean(workspace?.is_scratch);

  const normalizedQuery = query.trim().toLowerCase();

  const filteredChannels = useMemo(() => {
    if (!normalizedQuery) {
      return channels;
    }
    return channels.filter((ch) => {
      const label = (ch.title ?? ch.id).toLowerCase();
      return label.includes(normalizedQuery) || ch.lead_agent_id.toLowerCase().includes(normalizedQuery);
    });
  }, [channels, normalizedQuery]);

  const pinnedChannels = useMemo(() => {
    const pinnedSet = new Set(pinnedChannelIds);
    return filteredChannels.filter((ch) => pinnedSet.has(ch.id));
  }, [filteredChannels, pinnedChannelIds]);

  const otherProjects = useMemo(() => {
    return recentWorkspaces.filter((item) => {
      if (workspace && samePath(item.path, workspace.root_dir)) {
        return false;
      }
      if (!normalizedQuery) {
        return true;
      }
      return item.name.toLowerCase().includes(normalizedQuery);
    });
  }, [recentWorkspaces, workspace, normalizedQuery]);

  const handleConfirmDelete = async (channelId: string) => {
    setDeletingId(channelId);
    try {
      await onDeleteChannel(channelId);
      setConfirmDeleteId(null);
    } finally {
      setDeletingId(null);
    }
  };

  const renderChannelRow = (channel: ChannelSummary, pinnedView: boolean) => {
    const isSelected = channel.id === selectedChannelId;
    const isPinned = pinnedChannelIds.includes(channel.id);
    const label = channel.title ?? channel.id;
    const hasPending = channel.pending_approvals > 0;
    const isActiveStatus =
      channel.root_status === "waiting_approval" || channel.root_status === "paused";
    const isConfirming = confirmDeleteId === channel.id;
    const isDeleting = deletingId === channel.id;

    return (
      <div
        key={`${pinnedView ? "pin-" : ""}${channel.id}`}
        className={`channel-row ${isSelected ? "channel-row--active" : ""}`}
        role="listitem"
      >
        <button
          type="button"
          className="channel-row-main"
          onClick={() => onSelectChannel(channel.id)}
          title={`${label} · @${channel.lead_agent_id}`}
        >
          {(hasPending || isActiveStatus) && (
            <span className="channel-amber-dot" aria-label="Needs attention" />
          )}
          <span className="channel-row-title">{label}</span>
          {!isConfirming && (
            <time className="channel-row-time" dateTime={channel.created_at}>
              {formatRelativeTime(channel.created_at)}
            </time>
          )}
        </button>

        {isConfirming ? (
          <div className="channel-confirm-group">
            <button
              type="button"
              className="channel-confirm-btn channel-confirm-btn--danger"
              disabled={isDeleting}
              onClick={() => void handleConfirmDelete(channel.id)}
              aria-label={`Confirm delete ${label}`}
              title="Confirm delete"
            >
              <Check size={11} aria-hidden="true" />
            </button>
            <button
              type="button"
              className="channel-confirm-btn"
              disabled={isDeleting}
              onClick={() => setConfirmDeleteId(null)}
              aria-label="Cancel delete"
              title="Cancel"
            >
              <X size={11} aria-hidden="true" />
            </button>
          </div>
        ) : (
          <div className="channel-row-actions">
            <button
              type="button"
              className={`channel-pin-btn ${isPinned ? "channel-pin-btn--pinned" : ""}`}
              onClick={() => onTogglePinChannel(channel.id)}
              aria-label={isPinned ? `Unpin ${label}` : `Pin ${label}`}
              title={isPinned ? "Unpin run" : "Pin run"}
            >
              <Pin size={11} aria-hidden="true" />
            </button>
            <button
              type="button"
              className="channel-delete-btn"
              onClick={() => setConfirmDeleteId(channel.id)}
              aria-label={`Delete ${label}`}
              title="Delete run"
            >
              <Trash2 size={11} aria-hidden="true" />
            </button>
          </div>
        )}
      </div>
    );
  };

  const cleanRoot = workspace ? cleanDisplayPath(workspace.root_dir) : "";

  return (
    <aside className="sidebar" aria-label="Projects and runs">
      <div className="sidebar-top">
        <button type="button" className="btn-new-run" onClick={onNewRun}>
          <Plus size={14} aria-hidden="true" />
          <span>New Run</span>
        </button>

        <div className="sidebar-search">
          <Search size={13} className="sidebar-search-icon" aria-hidden="true" />
          <input
            ref={searchInputRef}
            type="search"
            className="sidebar-search-input"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter runs..."
            aria-label="Filter runs and projects"
          />
          <kbd className="sidebar-kbd" aria-hidden="true">
            Ctrl+K
          </kbd>
        </div>
      </div>

      <div className="sidebar-scroll">
        {pinnedChannels.length > 0 && (
          <section className="sidebar-group" aria-label="Pinned runs">
            <div className="sidebar-group-label">Pinned</div>
            <div className="sidebar-list" role="list">
              {pinnedChannels.map((ch) => renderChannelRow(ch, true))}
            </div>
          </section>
        )}

        <section className="sidebar-group" aria-label="No Project">
          <div className="sidebar-group-header">
            <span className="sidebar-group-label">No Project</span>
            <button
              type="button"
              className="sidebar-inline-action"
              onClick={onNewNoProjectRun}
              aria-label="New No Project run"
              title="New conversation without project"
            >
              <Plus size={13} aria-hidden="true" />
            </button>
          </div>

          <div className="project-tree-node">
            <button
              type="button"
              className={`project-folder-row ${isScratchActive ? "project-folder-row--active" : ""}`}
              onClick={() => {
                if (isScratchActive) {
                  setScratchExpanded((prev) => !prev);
                } else {
                  onSwitchToScratch();
                }
              }}
              aria-expanded={isScratchActive ? scratchExpanded : undefined}
              title={
                isScratchActive && workspace?.outputs_dir
                  ? `No Project · Artifacts: ${workspace.outputs_dir}`
                  : "Standalone conversations (no project folder required)"
              }
            >
              {isScratchActive ? (
                scratchExpanded ? (
                  <ChevronDown size={12} className="project-chevron" aria-hidden="true" />
                ) : (
                  <ChevronRight size={12} className="project-chevron" aria-hidden="true" />
                )
              ) : (
                <ChevronRight size={12} className="project-chevron" aria-hidden="true" />
              )}
              <Inbox size={13} className="project-folder-icon" aria-hidden="true" />
              <span className="project-folder-name">No Project</span>
            </button>

            {isScratchActive && scratchExpanded && (
              <div className="project-children" role="list">
                {filteredChannels.length === 0 ? (
                  <p className="sidebar-empty-note">
                    {normalizedQuery ? "No matching runs." : "No runs yet."}
                  </p>
                ) : (
                  filteredChannels.map((ch) => renderChannelRow(ch, false))
                )}
              </div>
            )}
          </div>
        </section>

        <section className="sidebar-group" aria-label="Projects">
          <div className="sidebar-group-header">
            <span className="sidebar-group-label">Projects</span>
            <button
              type="button"
              className="sidebar-inline-action"
              onClick={onOpenWorkspaceModal}
              aria-label="Open or create project"
              title="Open or create project"
            >
              <FolderPlus size={13} aria-hidden="true" />
            </button>
          </div>

          {workspace && !isScratchActive ? (
            <div className="project-tree-node">
              <button
                type="button"
                className="project-folder-row project-folder-row--active"
                onClick={() => setActiveProjectExpanded((prev) => !prev)}
                aria-expanded={activeProjectExpanded}
                title={cleanRoot}
              >
                {activeProjectExpanded ? (
                  <ChevronDown size={12} className="project-chevron" aria-hidden="true" />
                ) : (
                  <ChevronRight size={12} className="project-chevron" aria-hidden="true" />
                )}
                <FolderOpen size={13} className="project-folder-icon" aria-hidden="true" />
                <span className="project-folder-name">{workspace.name}</span>
              </button>

              {activeProjectExpanded && (
                <div className="project-children" role="list">
                  {filteredChannels.length === 0 ? (
                    <p className="sidebar-empty-note">
                      {normalizedQuery ? "No matching runs." : "No runs yet."}
                    </p>
                  ) : (
                    filteredChannels.map((ch) => renderChannelRow(ch, false))
                  )}
                </div>
              )}
            </div>
          ) : (
            otherProjects.length === 0 && (
              <button
                type="button"
                className="project-folder-row"
                onClick={onOpenWorkspaceModal}
              >
                <Folder size={13} className="project-folder-icon" aria-hidden="true" />
                <span className="project-folder-name">Open project…</span>
              </button>
            )
          )}

          {otherProjects.length > 0 && (
            <div className="project-recent-list">
              {otherProjects.map((proj) => (
                <button
                  key={proj.path}
                  type="button"
                  className="project-folder-row"
                  onClick={() => onSwitchWorkspace(proj.path)}
                  disabled={!proj.exists}
                  title={cleanDisplayPath(proj.path)}
                >
                  <ChevronRight size={12} className="project-chevron" aria-hidden="true" />
                  <Folder size={13} className="project-folder-icon" aria-hidden="true" />
                  <span className="project-folder-name">{proj.name}</span>
                </button>
              ))}
            </div>
          )}
        </section>
      </div>

      <footer className="sidebar-footer">
        <button
          type="button"
          className="sidebar-footer-btn"
          onClick={onOpenStudio}
          disabled={!workspace}
        >
          <Settings2 size={13} aria-hidden="true" />
          <span>Agent Studio</span>
        </button>
        <span className="sidebar-footer-dot" aria-hidden="true">
          ·
        </span>
        <button
          type="button"
          className="sidebar-footer-btn"
          onClick={onCheckModels}
          disabled={!workspace || checkingModels}
          title="Verify workspace models against 9Router"
        >
          <ShieldCheck size={13} aria-hidden="true" />
          <span>{checkingModels ? "Checking…" : "Models"}</span>
        </button>
      </footer>
    </aside>
  );
}
