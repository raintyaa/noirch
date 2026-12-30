import { type FormEvent, useEffect, useState } from "react";
import {
  PanelLeft,
  PanelRight,
  Plug,
  Settings,
  X,
} from "lucide-react";
import type { EventStreamStatus } from "../api/events";
import type { BackendConnection, ChannelSummary, WorkspaceResponse } from "../api/types";

export interface ConnectionBarProps {
  workspace: WorkspaceResponse | null;
  activeChannel: ChannelSummary | null;
  connection: BackendConnection | null;
  wsStatus: EventStreamStatus;
  sidebarOpen: boolean;
  inspectorOpen: boolean;
  onToggleSidebar: () => void;
  onToggleInspector: () => void;
  onOpenStudio: () => void;
  onConnectManual: (baseUrl: string, token: string) => void;
}

function wsLabel(status: EventStreamStatus): string {
  switch (status) {
    case "connected":
      return "Live";
    case "connecting":
      return "Connecting";
    case "error":
      return "Auth error";
    default:
      return "Offline";
  }
}

export function NoirchMark({ size = 18 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
      className="noirch-mark-svg"
    >
      <rect width="24" height="24" rx="5" fill="#ECEAE2" />
      <path
        d="M7.2 17.2V6.8h2.25l5.1 6.8V6.8h2.25v10.4h-2.18l-5.17-6.9v6.9H7.2Z"
        fill="#141411"
      />
    </svg>
  );
}

export function ConnectionBar({
  workspace,
  activeChannel,
  connection,
  wsStatus,
  sidebarOpen,
  inspectorOpen,
  onToggleSidebar,
  onToggleInspector,
  onOpenStudio,
  onConnectManual,
}: ConnectionBarProps) {
  const needsManualToken =
    connection !== null && connection.source === "manual" && !connection.token.trim();
  const [popoverOpen, setPopoverOpen] = useState(needsManualToken);
  const [urlInput, setUrlInput] = useState(connection?.baseUrl ?? "http://127.0.0.1:8765");
  const [tokenInput, setTokenInput] = useState(connection?.token ?? "");

  useEffect(() => {
    if (connection) {
      setUrlInput(connection.baseUrl);
      setTokenInput(connection.token);
      if (connection.source === "manual" && !connection.token.trim()) {
        setPopoverOpen(true);
      }
    }
  }, [connection]);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!urlInput.trim() || !tokenInput.trim()) {
      return;
    }
    onConnectManual(urlInput.trim(), tokenInput.trim());
    setPopoverOpen(false);
  };

  const channelLabel = activeChannel ? (activeChannel.title ?? activeChannel.id) : null;
  const showConnect =
    !connection ||
    connection.source === "manual" ||
    wsStatus === "error" ||
    wsStatus === "disconnected";

  return (
    <header className="connection-bar">
      <div className="connection-brand">
        <button
          type="button"
          className={`icon-btn ${sidebarOpen ? "icon-btn--active" : ""}`}
          onClick={onToggleSidebar}
          aria-label="Toggle sidebar"
          aria-pressed={sidebarOpen}
          title="Toggle sidebar (Ctrl+B)"
        >
          <PanelLeft size={15} aria-hidden="true" />
        </button>

        <div className="brand-lockup">
          <NoirchMark size={18} />
          <span className="brand-title">Noirch</span>
        </div>

        {workspace && (
          <nav className="topbar-breadcrumb" aria-label="Active location">
            <span className="breadcrumb-sep" aria-hidden="true">
              /
            </span>
            <span className="breadcrumb-workspace">{workspace.name}</span>
            {channelLabel && (
              <>
                <span className="breadcrumb-sep" aria-hidden="true">
                  /
                </span>
                <span className="breadcrumb-channel" title={channelLabel}>
                  {channelLabel}
                </span>
              </>
            )}
          </nav>
        )}
      </div>

      <div className="connection-actions">
        <span
          className={`ws-indicator ws-indicator--${wsStatus}`}
          role="status"
          aria-live="polite"
        >
          <span className={`ws-dot ws-dot--${wsStatus}`} aria-hidden="true" />
          <span>{wsLabel(wsStatus)}</span>
        </span>

        {showConnect && (
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setPopoverOpen((open) => !open)}
            aria-expanded={popoverOpen}
          >
            <Plug size={12} aria-hidden="true" />
            <span>Connect</span>
          </button>
        )}

        <button
          type="button"
          className={`icon-btn ${inspectorOpen ? "icon-btn--active" : ""}`}
          onClick={onToggleInspector}
          aria-label="Toggle inspector"
          aria-pressed={inspectorOpen}
          title="Toggle inspector (Ctrl+I)"
        >
          <PanelRight size={15} aria-hidden="true" />
        </button>

        <button
          type="button"
          className="icon-btn"
          onClick={onOpenStudio}
          disabled={!workspace}
          aria-label="Open Agent Studio"
          title="Agent Studio & Settings"
        >
          <Settings size={15} aria-hidden="true" />
        </button>
      </div>

      {popoverOpen && (
        <form className="connection-popover" onSubmit={handleSubmit}>
          <div className="popover-title">
            <span>Connect to noirch serve</span>
            <button
              type="button"
              className="icon-btn"
              onClick={() => setPopoverOpen(false)}
              aria-label="Close connection popover"
            >
              <X size={14} />
            </button>
          </div>
          <div className="field-group">
            <label htmlFor="noirch-server-url">Server URL (loopback)</label>
            <input
              id="noirch-server-url"
              className="text-input"
              type="url"
              value={urlInput}
              onChange={(e) => setUrlInput(e.target.value)}
              placeholder="http://127.0.0.1:8765"
              required
            />
          </div>
          <div className="field-group">
            <label htmlFor="noirch-server-token">Bearer token</label>
            <input
              id="noirch-server-token"
              className="text-input"
              type="password"
              autoComplete="off"
              value={tokenInput}
              onChange={(e) => setTokenInput(e.target.value)}
              placeholder="Paste NOIRCH_SERVER_TOKEN"
              required
            />
          </div>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={!urlInput.trim() || !tokenInput.trim()}
          >
            Apply Connection
          </button>
        </form>
      )}
    </header>
  );
}
