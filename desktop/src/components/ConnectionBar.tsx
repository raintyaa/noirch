import { type FormEvent, useEffect, useState } from "react";
import { Plug, RefreshCw, ShieldCheck, X } from "lucide-react";
import type { EventStreamStatus } from "../api/events";
import type { BackendConnection, WorkspaceResponse } from "../api/types";

export interface ConnectionBarProps {
  workspace: WorkspaceResponse | null;
  connection: BackendConnection | null;
  wsStatus: EventStreamStatus;
  checkingModels: boolean;
  onCheckModels: () => void;
  onConnectManual: (baseUrl: string, token: string) => void;
}

function wsLabel(status: EventStreamStatus): string {
  switch (status) {
    case "connected":
      return "Live";
    case "connecting":
      return "Connecting";
    case "error":
      return "Auth / WS error";
    default:
      return "Offline";
  }
}

export function ConnectionBar({
  workspace,
  connection,
  wsStatus,
  checkingModels,
  onCheckModels,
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

  return (
    <header className="connection-bar">
      <div className="connection-brand">
        <div className="brand-mark" aria-hidden="true">
          N
        </div>
        <span className="brand-title">Noirch Workbench</span>
        {workspace && (
          <span className="workspace-pill" title={workspace.root_dir}>
            <strong>{workspace.name}</strong>
            <span>· lead: @{workspace.lead_agent_id}</span>
          </span>
        )}
      </div>

      <div className="connection-actions">
        <span className="ws-indicator" role="status" aria-live="polite">
          <span className={`ws-dot ws-dot--${wsStatus}`} aria-hidden="true" />
          <span>{wsLabel(wsStatus)}</span>
        </span>

        <button
          type="button"
          className="btn btn-sm"
          onClick={onCheckModels}
          disabled={!workspace || checkingModels}
        >
          {checkingModels ? (
            <RefreshCw size={13} aria-hidden="true" />
          ) : (
            <ShieldCheck size={13} aria-hidden="true" />
          )}
          <span>{checkingModels ? "Checking..." : "Check Models"}</span>
        </button>

        {(!connection || connection.source === "manual" || wsStatus === "error" || wsStatus === "disconnected") && (
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setPopoverOpen((open) => !open)}
            aria-expanded={popoverOpen}
          >
            <Plug size={13} aria-hidden="true" />
            <span>Connect</span>
          </button>
        )}
      </div>

      {popoverOpen && (
        <form className="connection-popover" onSubmit={handleSubmit}>
          <div className="popover-title">
            <span>Connect to noirch serve</span>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setPopoverOpen(false)}
              aria-label="Close connection popover"
            >
              <X size={13} />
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
