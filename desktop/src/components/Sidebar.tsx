import { FolderOpen, Plus } from "lucide-react";
import type { ChannelSummary, WorkspaceResponse } from "../api/types";
import { StatusBadge } from "./StatusBadge";

export interface SidebarProps {
  workspace: WorkspaceResponse | null;
  channels: ChannelSummary[];
  selectedChannelId: string | null;
  onSelectChannel: (channelId: string) => void;
  onNewRun: () => void;
  onOpenWorkspaceModal: () => void;
}

function formatShortTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function Sidebar({
  workspace,
  channels,
  selectedChannelId,
  onSelectChannel,
  onNewRun,
  onOpenWorkspaceModal,
}: SidebarProps) {
  return (
    <aside className="sidebar" aria-label="Workspace channels">
      <div className="sidebar-header">
        <button
          type="button"
          className="workspace-switcher"
          onClick={onOpenWorkspaceModal}
          title={workspace ? workspace.root_dir : "Open or create a project folder"}
        >
          <span className="workspace-switcher-main">
            <FolderOpen size={14} aria-hidden="true" />
            <span className="workspace-switcher-name">
              {workspace ? workspace.name : "Projects"}
            </span>
          </span>
          <span className="workspace-switcher-hint">Switch</span>
        </button>

        <button type="button" className="btn btn-primary" onClick={onNewRun}>
          <Plus size={14} aria-hidden="true" />
          <span>New Run</span>
        </button>
        {workspace && (
          <div className="sidebar-workspace-meta" title={workspace.root_dir}>
            {workspace.root_dir}
          </div>
        )}
      </div>

      <div className="sidebar-section-label">Channels ({channels.length})</div>

      <div className="channel-list" role="list">
        {channels.length === 0 ? (
          <p className="muted-note" style={{ padding: "8px 10px" }}>
            No runs yet. Start a new run from the composer.
          </p>
        ) : (
          channels.map((channel) => {
            const isSelected = channel.id === selectedChannelId;
            return (
              <button
                key={channel.id}
                type="button"
                role="listitem"
                className={`channel-item ${isSelected ? "channel-item--active" : ""}`}
                onClick={() => onSelectChannel(channel.id)}
              >
                <div className="channel-item-top">
                  <span className="channel-id" title={channel.id}>
                    {channel.id}
                  </span>
                  {channel.pending_approvals > 0 && (
                    <span
                      className="pending-pill"
                      title={`${channel.pending_approvals} pending approval(s)`}
                    >
                      {channel.pending_approvals}
                    </span>
                  )}
                </div>
                <div className="channel-item-meta">
                  <StatusBadge status={channel.root_status ?? channel.status} />
                  <span>
                    {channel.task_count} {channel.task_count === 1 ? "task" : "tasks"}
                  </span>
                </div>
                <div className="channel-item-meta">
                  <span>@{channel.lead_agent_id}</span>
                  <span>{formatShortTime(channel.created_at)}</span>
                </div>
              </button>
            );
          })
        )}
      </div>
    </aside>
  );
}
