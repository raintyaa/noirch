import { type FormEvent, type MouseEvent, useEffect, useState } from "react";
import {
  Copy,
  Minus,
  PanelLeft,
  PanelRight,
  Plug,
  Settings,
  Square,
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
  showWindowControls?: boolean;
  isMaximized?: boolean;
  onToggleSidebar: () => void;
  onToggleInspector: () => void;
  onOpenStudio: () => void;
  onConnectManual: (baseUrl: string, token: string) => void;
  onStartDrag?: () => void;
  onMinimize?: () => void;
  onToggleMaximize?: () => void;
  onCloseWindow?: () => void;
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
      <path d="M4 4H9.2L20 20H14.8Z" fill="currentColor" />
      <path d="M4 9.8L10.9 20H4Z" fill="currentColor" />
      <path d="M13.1 4H20V14.2Z" fill="currentColor" />
    </svg>
  );
}

function isInteractiveTarget(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) {
    return false;
  }
  return Boolean(target.closest("button, input, select, textarea, a, form"));
}

export function ConnectionBar({
  workspace,
  activeChannel,
  connection,
  wsStatus,
  sidebarOpen,
  inspectorOpen,
  showWindowControls = false,
  isMaximized = false,
  onToggleSidebar,
  onToggleInspector,
  onOpenStudio,
  onConnectManual,
  onStartDrag,
  onMinimize,
  onToggleMaximize,
  onCloseWindow,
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

  const handleBarMouseDown = (event: MouseEvent<HTMLElement>) => {
    if (!showWindowControls || event.button !== 0 || isInteractiveTarget(event.target)) {
      return;
    }
    if (event.detail === 1) {
      onStartDrag?.();
    }
  };

  const handleBarDoubleClick = (event: MouseEvent<HTMLElement>) => {
    if (!showWindowControls || isInteractiveTarget(event.target)) {
      return;
    }
    onToggleMaximize?.();
  };

  const channelLabel = activeChannel ? (activeChannel.title ?? activeChannel.id) : null;
  const showConnect =
    !connection ||
    connection.source === "manual" ||
    wsStatus === "error" ||
    wsStatus === "disconnected";

  return (
    <header
      className="connection-bar"
      onMouseDown={handleBarMouseDown}
      onDoubleClick={handleBarDoubleClick}
    >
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
          <NoirchMark size={17} />
          <span className="brand-title">Noirch</span>
        </div>

        {workspace && (
          <nav className="topbar-breadcrumb" aria-label="Active location">
            <span className="breadcrumb-sep" aria-hidden="true">
              /
            </span>
            <span className="breadcrumb-workspace">
              {workspace.is_scratch ? "No Project" : workspace.name}
            </span>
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

        {showWindowControls && (
          <>
            <span className="window-controls-sep" aria-hidden="true" />
            <div className="window-controls" role="group" aria-label="Window controls">
              <button
                type="button"
                className="win-btn"
                onClick={onMinimize}
                aria-label="Minimize window"
                title="Minimize"
              >
                <Minus size={13} aria-hidden="true" />
              </button>
              <button
                type="button"
                className="win-btn"
                onClick={onToggleMaximize}
                aria-label={isMaximized ? "Restore window" : "Maximize window"}
                title={isMaximized ? "Restore" : "Maximize"}
              >
                {isMaximized ? (
                  <Copy size={11} aria-hidden="true" />
                ) : (
                  <Square size={11} aria-hidden="true" />
                )}
              </button>
              <button
                type="button"
                className="win-btn win-btn--close"
                onClick={onCloseWindow}
                aria-label="Close window"
                title="Close"
              >
                <X size={13} aria-hidden="true" />
              </button>
            </div>
          </>
        )}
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
