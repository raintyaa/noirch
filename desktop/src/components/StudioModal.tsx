import { useEffect, useMemo, useRef, useState } from "react";
import { Plus, RefreshCw, Save, Trash2, X } from "lucide-react";
import type {
  AgentDetailResponse,
  CreateAgentRequest,
  RolePresetResponse,
  ToolPermissionMode,
  UpdateAgentRequest,
  UpdateWorkspaceSettingsRequest,
  WorkspaceLibraryResponse,
  WorkspaceResponse,
} from "../api/types";
import { ModelPicker } from "./ModelPicker";
import { useContainWheelScroll, useStopBackdropWheel } from "../utils/scroll";

const MAX_PROMPT_CHARS = 20_000;
const QUICK_PRESET_IDS = [
  "strategist",
  "critic",
  "architect",
  "reviewer",
  "coder",
  "researcher",
  "scriptwriter",
];

export interface StudioModalProps {
  open: boolean;
  workspace: WorkspaceResponse | null;
  models: string[];
  modelsError: string | null;
  rolePresets?: RolePresetResponse[];
  library?: WorkspaceLibraryResponse | null;
  initialAgentId: string | null;
  onClose: () => void;
  onRefreshModels: () => Promise<void>;
  onSyncLibrary?: () => Promise<void>;
  onGetAgentDetail: (agentId: string) => Promise<AgentDetailResponse>;
  onCreateAgent: (payload: CreateAgentRequest) => Promise<void>;
  onUpdateAgent: (agentId: string, payload: UpdateAgentRequest) => Promise<void>;
  onDeleteAgent: (agentId: string) => Promise<void>;
  onUpdateSettings: (payload: UpdateWorkspaceSettingsRequest) => Promise<void>;
}

type StudioTab = "agents" | "policy" | "library";

export function StudioModal({
  open,
  workspace,
  models,
  modelsError,
  rolePresets = [],
  library = null,
  initialAgentId,
  onClose,
  onRefreshModels,
  onSyncLibrary,
  onGetAgentDetail,
  onCreateAgent,
  onUpdateAgent,
  onDeleteAgent,
  onUpdateSettings,
}: StudioModalProps) {
  const [tab, setTab] = useState<StudioTab>("agents");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [isNew, setIsNew] = useState(false);

  const [agentId, setAgentId] = useState("");
  const [agentName, setAgentName] = useState("");
  const [agentRole, setAgentRole] = useState("");
  const [agentModel, setAgentModel] = useState("");
  const [agentTemperature, setAgentTemperature] = useState("");
  const [agentPrompt, setAgentPrompt] = useState("");
  const [appliedPresetId, setAppliedPresetId] = useState<string | null>(null);
  const [appliedPresetName, setAppliedPresetName] = useState<string | null>(null);

  const [wsName, setWsName] = useState("");
  const [leadAgentId, setLeadAgentId] = useState("");
  const [gateFinalize, setGateFinalize] = useState(true);
  const [gateHandoff, setGateHandoff] = useState(false);
  const [maxTurns, setMaxTurns] = useState(8);
  const [maxHops, setMaxHops] = useState(4);
  const [packetBudget, setPacketBudget] = useState(60_000);
  const [turnTimeout, setTurnTimeout] = useState(120);
  const [toolsEnabled, setToolsEnabled] = useState(true);
  const [toolsReadOnly, setToolsReadOnly] = useState<ToolPermissionMode>("auto");
  const [toolsFileWrite, setToolsFileWrite] = useState<ToolPermissionMode>("ask");
  const [toolsShellExec, setToolsShellExec] = useState<ToolPermissionMode>("ask");
  const [maxToolSteps, setMaxToolSteps] = useState(12);
  const [commandTimeout, setCommandTimeout] = useState(60);
  const [activeRules, setActiveRules] = useState<string[]>([]);
  const [activeSkills, setActiveSkills] = useState<string[]>([]);
  const [libraryFilter, setLibraryFilter] = useState("");
  const [syncingLibrary, setSyncingLibrary] = useState(false);

  const [busy, setBusy] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const backdropRef = useRef<HTMLDivElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);

  useStopBackdropWheel(backdropRef, open && Boolean(workspace));
  useContainWheelScroll(panelRef, open && Boolean(workspace));

  const groupedPresets = useMemo(() => {
    const groups = new Map<string, RolePresetResponse[]>();
    for (const preset of rolePresets) {
      const list = groups.get(preset.category) ?? [];
      list.push(preset);
      groups.set(preset.category, list);
    }
    return Array.from(groups.entries());
  }, [rolePresets]);

  const quickPresets = useMemo(
    () =>
      QUICK_PRESET_IDS.map((id) => rolePresets.find((p) => p.id === id)).filter(
        (p): p is RolePresetResponse => p !== undefined,
      ),
    [rolePresets],
  );

  useEffect(() => {
    if (!open || !workspace) {
      return;
    }
    setError(null);
    setAppliedPresetId(null);
    setAppliedPresetName(null);
    setTab("agents");
    setWsName(workspace.name);
    setLeadAgentId(workspace.lead_agent_id);
    setGateFinalize(workspace.approval_on.includes("finalize"));
    setGateHandoff(workspace.approval_on.includes("handoff"));
    setMaxTurns(workspace.max_turns_per_task);
    setMaxHops(workspace.max_hops_per_request);
    setPacketBudget(workspace.packet_char_budget);
    setTurnTimeout(workspace.turn_timeout_seconds);
    setToolsEnabled(workspace.tools?.enabled ?? true);
    setToolsReadOnly(workspace.tools?.read_only ?? "auto");
    setToolsFileWrite(workspace.tools?.file_write ?? "ask");
    setToolsShellExec(workspace.tools?.shell_exec ?? "ask");
    setMaxToolSteps(workspace.tools?.max_tool_steps_per_turn ?? 12);
    setCommandTimeout(workspace.tools?.command_timeout_seconds ?? 60);
    setActiveRules(workspace.active_rules ?? []);
    setActiveSkills(workspace.active_skills ?? []);

    if (initialAgentId === "__new__") {
      setIsNew(true);
      setSelectedId(null);
      setAgentId("");
      setAgentName("");
      setAgentRole("");
      setAgentModel(models[0] ?? workspace.agents[0]?.model ?? "");
      setAgentTemperature("");
      setAgentPrompt("");
      return;
    }

    const fallbackId = initialAgentId ?? workspace.agents[0]?.id ?? null;
    setIsNew(false);
    setSelectedId(fallbackId);
  }, [open, workspace, initialAgentId]);

  useEffect(() => {
    if (!open || !workspace || isNew || !selectedId) {
      return;
    }
    let active = true;
    setLoadingDetail(true);
    setError(null);
    void onGetAgentDetail(selectedId)
      .then((detail) => {
        if (!active) {
          return;
        }
        setAgentId(detail.id);
        setAgentName(detail.name);
        setAgentRole(detail.role);
        setAgentModel(detail.model);
        setAgentTemperature(
          typeof detail.temperature === "number" ? String(detail.temperature) : "",
        );
        setAgentPrompt(detail.system_prompt);
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load agent details.");
        }
      })
      .finally(() => {
        if (active) {
          setLoadingDetail(false);
        }
      });
    return () => {
      active = false;
    };
  }, [open, workspace, isNew, selectedId, onGetAgentDetail]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, busy, onClose]);

  if (!open || !workspace) {
    return null;
  }

  const startNewAgent = () => {
    setIsNew(true);
    setSelectedId(null);
    setAgentId("");
    setAgentName("");
    setAgentRole("");
    setAgentModel(models[0] ?? workspace.agents[0]?.model ?? "");
    setAgentTemperature("");
    setAgentPrompt("");
    setAppliedPresetId(null);
    setAppliedPresetName(null);
    setError(null);
  };

  const applyPreset = (preset: RolePresetResponse) => {
    if (isNew) {
      const takenIds = new Set(workspace.agents.map((a) => a.id.toLowerCase()));
      let candidateId = preset.id;
      let suffix = 2;
      while (takenIds.has(candidateId.toLowerCase())) {
        candidateId = `${preset.id}-${suffix}`;
        suffix += 1;
      }
      setAgentId(candidateId);
      setAgentName(preset.name);
    } else if (!agentName.trim()) {
      setAgentName(preset.name);
    }
    setAgentRole(preset.role);
    setAgentPrompt(preset.system_prompt);
    setAppliedPresetId(preset.id);
    setAppliedPresetName(preset.name);
    setError(null);
  };

  const handleSaveAgent = async () => {
    if (!agentId.trim() || !agentName.trim() || !agentRole.trim() || !agentModel.trim()) {
      setError("Agent ID, name, role, and model are required.");
      return;
    }
    const rawTemp = agentTemperature.trim();
    let parsedTemp: number | null = null;
    if (rawTemp !== "") {
      const candidate = Number(rawTemp);
      if (Number.isNaN(candidate) || candidate < 0 || candidate > 2) {
        setError("Temperature must be a number between 0.0 and 2.0 (or leave blank for default).");
        return;
      }
      parsedTemp = candidate;
    }

    setBusy(true);
    setError(null);
    try {
      if (isNew) {
        const cleanId = agentId.trim();
        const createPayload: CreateAgentRequest = {
          id: cleanId,
          name: agentName.trim(),
          role: agentRole.trim(),
          model: agentModel.trim(),
          system_prompt: agentPrompt,
        };
        if (parsedTemp !== null) {
          createPayload.temperature = parsedTemp;
        }
        await onCreateAgent(createPayload);
        setIsNew(false);
        setSelectedId(cleanId);
      } else if (selectedId) {
        await onUpdateAgent(selectedId, {
          name: agentName.trim(),
          role: agentRole.trim(),
          model: agentModel.trim(),
          system_prompt: agentPrompt,
          temperature: parsedTemp,
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save agent.");
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteAgent = async () => {
    if (!selectedId || isNew) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onDeleteAgent(selectedId);
      const next = workspace.agents.find((a) => a.id !== selectedId)?.id ?? null;
      setSelectedId(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete agent.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveSettings = async () => {
    const approvalOn: string[] = [];
    if (gateFinalize) {
      approvalOn.push("finalize");
    }
    if (gateHandoff) {
      approvalOn.push("handoff");
    }
    setBusy(true);
    setError(null);
    try {
      await onUpdateSettings({
        name: wsName.trim(),
        lead_agent_id: leadAgentId,
        approval_on: approvalOn,
        max_turns_per_task: maxTurns,
        max_hops_per_request: maxHops,
        packet_char_budget: packetBudget,
        turn_timeout_seconds: turnTimeout,
        tools_enabled: toolsEnabled,
        tools_read_only: toolsReadOnly,
        tools_file_write: toolsFileWrite,
        tools_shell_exec: toolsShellExec,
        max_tool_steps_per_turn: maxToolSteps,
        command_timeout_seconds: commandTimeout,
        active_rules: activeRules,
        active_skills: activeSkills,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save workspace settings.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveLibrary = async () => {
    setBusy(true);
    setError(null);
    try {
      await onUpdateSettings({
        active_rules: activeRules,
        active_skills: activeSkills,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save rules & skills.");
    } finally {
      setBusy(false);
    }
  };

  const handleSync = async () => {
    if (!onSyncLibrary) {
      return;
    }
    setSyncingLibrary(true);
    setError(null);
    try {
      await onSyncLibrary();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to sync Antigravity library.");
    } finally {
      setSyncingLibrary(false);
    }
  };

  const isLead = !isNew && selectedId === workspace.lead_agent_id;
  const isLastAgent = workspace.agents.length <= 1;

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
        className="modal-panel studio-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="studio-modal-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-header">
          <div>
            <h2 id="studio-modal-title" className="modal-title">
              Agent &amp; Model Studio
            </h2>
            <p className="modal-subtitle">
              Configure agents, Markdown prompts, 9Router model routes, and guardrail limits.
            </p>
          </div>
          <div style={{ display: "flex", gap: 6 }}>
            <button
              type="button"
              className="btn btn-sm"
              disabled={busy}
              onClick={() => void onRefreshModels()}
            >
              <RefreshCw size={13} aria-hidden="true" />
              <span>Refresh Models</span>
            </button>
            <button
              type="button"
              className="btn btn-sm"
              aria-label="Close studio dialog"
              disabled={busy}
              onClick={onClose}
            >
              <X size={14} />
            </button>
          </div>
        </div>

        <div className="inspector-tabs inspector-tabs--three" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "agents"}
            className={`inspector-tab ${tab === "agents" ? "inspector-tab--active" : ""}`}
            onClick={() => setTab("agents")}
          >
            Agents &amp; Prompts
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "policy"}
            className={`inspector-tab ${tab === "policy" ? "inspector-tab--active" : ""}`}
            onClick={() => setTab("policy")}
          >
            Policy &amp; Limits
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "library"}
            className={`inspector-tab ${tab === "library" ? "inspector-tab--active" : ""}`}
            onClick={() => setTab("library")}
          >
            Rules &amp; Skills
          </button>
        </div>

        {modelsError && (
          <div className="banner banner--amber" role="alert">
            <span>9Router catalog unavailable: {modelsError}. You can still enter a route ID.</span>
          </div>
        )}

        {error && (
          <div className="banner banner--error" role="alert">
            <span>{error}</span>
          </div>
        )}

        {tab === "agents" && (
          <div className="studio-layout">
            <div className="studio-agent-list">
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={busy}
                onClick={startNewAgent}
              >
                <Plus size={13} aria-hidden="true" />
                <span>Add Agent</span>
              </button>
              {workspace.agents.map((agent) => {
                const active = !isNew && selectedId === agent.id;
                return (
                  <button
                    key={agent.id}
                    type="button"
                    className={`channel-item ${active ? "channel-item--active" : ""}`}
                    onClick={() => {
                      setIsNew(false);
                      setSelectedId(agent.id);
                      setAppliedPresetId(null);
                      setAppliedPresetName(null);
                    }}
                  >
                    <div className="channel-item-top">
                      <span className="agent-name">{agent.name}</span>
                      {agent.id === workspace.lead_agent_id && (
                        <span className="status-badge status-badge--blue">lead</span>
                      )}
                    </div>
                    <span className="recent-item-path">@{agent.id}</span>
                    <span className="agent-model">{agent.model}</span>
                  </button>
                );
              })}
            </div>

            <div className="studio-editor">
              {loadingDetail ? (
                <p className="muted-note">Loading agent definition...</p>
              ) : (
                <>
                  {rolePresets.length > 0 && (
                    <div className="preset-picker-box">
                      <div className="field-group">
                        <label htmlFor="studio-role-preset">Role Template</label>
                        <select
                          id="studio-role-preset"
                          aria-label="Role template"
                          className="text-input"
                          value={appliedPresetId ?? ""}
                          disabled={busy}
                          onChange={(e) => {
                            const chosen = rolePresets.find((p) => p.id === e.target.value);
                            if (chosen) {
                              applyPreset(chosen);
                            }
                          }}
                        >
                          <option value="">Choose a role preset to auto-fill prompt…</option>
                          {groupedPresets.map(([category, items]) => (
                            <optgroup key={category} label={category}>
                              {items.map((preset) => (
                                <option key={preset.id} value={preset.id}>
                                  {preset.name} — {preset.summary}
                                </option>
                              ))}
                            </optgroup>
                          ))}
                        </select>
                      </div>

                      {quickPresets.length > 0 && (
                        <div className="preset-chip-row" aria-label="Quick role templates">
                          {quickPresets.map((preset) => (
                            <button
                              key={preset.id}
                              type="button"
                              className={`preset-chip ${appliedPresetId === preset.id ? "preset-chip--active" : ""}`}
                              disabled={busy}
                              onClick={() => applyPreset(preset)}
                              title={preset.role}
                            >
                              {preset.name}
                            </button>
                          ))}
                        </div>
                      )}

                      {appliedPresetName && (
                        <div className="preset-applied-note">
                          Applied &ldquo;{appliedPresetName}&rdquo; template — review or customize
                          below, then Save.
                        </div>
                      )}
                    </div>
                  )}

                  <div className="template-grid">
                    <div className="field-group">
                      <label htmlFor="studio-agent-id">Agent ID</label>
                      <input
                        id="studio-agent-id"
                        className="text-input"
                        value={agentId}
                        onChange={(e) => setAgentId(e.target.value)}
                        placeholder="e.g. coder"
                        disabled={busy || !isNew}
                      />
                    </div>
                    <div className="field-group">
                      <label htmlFor="studio-agent-name">Display Name</label>
                      <input
                        id="studio-agent-name"
                        className="text-input"
                        value={agentName}
                        onChange={(e) => setAgentName(e.target.value)}
                        placeholder="e.g. Coder"
                        disabled={busy}
                      />
                    </div>
                  </div>

                  <div className="field-group">
                    <label htmlFor="studio-agent-role">Role</label>
                    <input
                      id="studio-agent-role"
                      className="text-input"
                      value={agentRole}
                      onChange={(e) => setAgentRole(e.target.value)}
                      placeholder="Short description of responsibilities"
                      disabled={busy}
                    />
                  </div>

                  <div className="template-grid">
                    <div className="field-group">
                      <label htmlFor="studio-agent-model">Model Route (9Router)</label>
                      <ModelPicker
                        id="studio-agent-model"
                        ariaLabel="Agent model"
                        value={agentModel}
                        models={models}
                        disabled={busy}
                        onChange={setAgentModel}
                      />
                    </div>
                    <div className="field-group">
                      <label htmlFor="studio-agent-temperature">Temperature (optional)</label>
                      <input
                        id="studio-agent-temperature"
                        type="number"
                        min={0}
                        max={2}
                        step={0.1}
                        className="text-input"
                        value={agentTemperature}
                        onChange={(e) => setAgentTemperature(e.target.value)}
                        placeholder="Provider default"
                        aria-label="Temperature"
                        disabled={busy}
                      />
                    </div>
                  </div>

                  <div className="field-group">
                    <label htmlFor="studio-agent-prompt">
                      System Prompt (Markdown) — {agentPrompt.length.toLocaleString()} /{" "}
                      {MAX_PROMPT_CHARS.toLocaleString()} chars
                    </label>
                    <textarea
                      id="studio-agent-prompt"
                      className="text-area studio-prompt-area"
                      value={agentPrompt}
                      onChange={(e) => setAgentPrompt(e.target.value)}
                      rows={9}
                      placeholder="Instructions for this agent..."
                      disabled={busy}
                    />
                  </div>

                  <div className="studio-actions">
                    {!isNew && selectedId && (
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        disabled={busy || isLead || isLastAgent}
                        title={
                          isLead
                            ? "Change lead agent in Policy & Limits before deleting."
                            : isLastAgent
                              ? "Workspace must keep at least one agent."
                              : "Delete agent"
                        }
                        onClick={() => void handleDeleteAgent()}
                      >
                        <Trash2 size={13} aria-hidden="true" />
                        <span>Delete Agent</span>
                      </button>
                    )}
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={busy}
                      onClick={() => void handleSaveAgent()}
                    >
                      <Save size={14} aria-hidden="true" />
                      <span>{busy ? "Saving..." : isNew ? "Create Agent" : "Save Agent"}</span>
                    </button>
                  </div>
                </>
              )}
            </div>
          </div>
        )}

        {tab === "policy" && (
          <div className="modal-section">
            <div className="template-grid">
              <div className="field-group">
                <label htmlFor="studio-ws-name">Workspace Name</label>
                <input
                  id="studio-ws-name"
                  className="text-input"
                  value={wsName}
                  onChange={(e) => setWsName(e.target.value)}
                  disabled={busy}
                />
              </div>
              <div className="field-group">
                <label htmlFor="studio-lead-agent">Lead Agent</label>
                <select
                  id="studio-lead-agent"
                  className="text-input"
                  value={leadAgentId}
                  onChange={(e) => setLeadAgentId(e.target.value)}
                  disabled={busy}
                >
                  {workspace.agents.map((agent) => (
                    <option key={agent.id} value={agent.id}>
                      {agent.name} (@{agent.id})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="field-group">
              <label>Human Approval Gates</label>
              <div className="checkbox-row">
                <label className="checkbox-item">
                  <input
                    type="checkbox"
                    checked={gateFinalize}
                    onChange={(e) => setGateFinalize(e.target.checked)}
                    disabled={busy}
                  />
                  <span>finalize (require approval before writing final outputs)</span>
                </label>
                <label className="checkbox-item">
                  <input
                    type="checkbox"
                    checked={gateHandoff}
                    onChange={(e) => setGateHandoff(e.target.checked)}
                    disabled={busy}
                  />
                  <span>handoff (require approval before delegating between agents)</span>
                </label>
              </div>
            </div>

            <div className="template-grid">
              <div className="field-group">
                <label htmlFor="studio-max-turns">Max turns / task</label>
                <input
                  id="studio-max-turns"
                  type="number"
                  min={1}
                  className="text-input"
                  value={maxTurns}
                  onChange={(e) => setMaxTurns(Math.max(1, Number(e.target.value) || 1))}
                  disabled={busy}
                />
              </div>
              <div className="field-group">
                <label htmlFor="studio-max-hops">Max hops / request</label>
                <input
                  id="studio-max-hops"
                  type="number"
                  min={1}
                  className="text-input"
                  value={maxHops}
                  onChange={(e) => setMaxHops(Math.max(1, Number(e.target.value) || 1))}
                  disabled={busy}
                />
              </div>
              <div className="field-group">
                <label htmlFor="studio-packet-budget">Packet budget (chars)</label>
                <input
                  id="studio-packet-budget"
                  type="number"
                  min={1000}
                  step={1000}
                  className="text-input"
                  value={packetBudget}
                  onChange={(e) => setPacketBudget(Math.max(1000, Number(e.target.value) || 1000))}
                  disabled={busy}
                />
              </div>
              <div className="field-group">
                <label htmlFor="studio-turn-timeout">Turn timeout (seconds)</label>
                <input
                  id="studio-turn-timeout"
                  type="number"
                  min={10}
                  className="text-input"
                  value={turnTimeout}
                  onChange={(e) => setTurnTimeout(Math.max(10, Number(e.target.value) || 10))}
                  disabled={busy}
                />
              </div>
            </div>

            <div className="field-group">
              <label>Coding Tool Harness Permissions</label>
              <div className="checkbox-row">
                <label className="checkbox-item">
                  <input
                    type="checkbox"
                    checked={toolsEnabled}
                    onChange={(e) => setToolsEnabled(e.target.checked)}
                    disabled={busy}
                  />
                  <span>Enable native coding tools (list/read/search/edit/git/shell)</span>
                </label>
              </div>
            </div>

            <div className="template-grid">
              <div className="field-group">
                <label htmlFor="studio-tools-read">Read-only tools</label>
                <select
                  id="studio-tools-read"
                  className="text-input"
                  value={toolsReadOnly}
                  onChange={(e) => setToolsReadOnly(e.target.value as ToolPermissionMode)}
                  disabled={busy || !toolsEnabled}
                >
                  <option value="auto">auto (run immediately)</option>
                  <option value="ask">ask (require approval)</option>
                  <option value="deny">deny (blocked)</option>
                </select>
              </div>
              <div className="field-group">
                <label htmlFor="studio-tools-write">File edits / writes / deletes</label>
                <select
                  id="studio-tools-write"
                  className="text-input"
                  value={toolsFileWrite}
                  onChange={(e) => setToolsFileWrite(e.target.value as ToolPermissionMode)}
                  disabled={busy || !toolsEnabled}
                >
                  <option value="ask">ask (review diff first)</option>
                  <option value="auto">auto (apply immediately)</option>
                  <option value="deny">deny (blocked)</option>
                </select>
              </div>
              <div className="field-group">
                <label htmlFor="studio-tools-shell">Shell commands (run_command)</label>
                <select
                  id="studio-tools-shell"
                  className="text-input"
                  value={toolsShellExec}
                  onChange={(e) => setToolsShellExec(e.target.value as ToolPermissionMode)}
                  disabled={busy || !toolsEnabled}
                >
                  <option value="ask">ask (review command first)</option>
                  <option value="auto">auto (run immediately)</option>
                  <option value="deny">deny (blocked)</option>
                </select>
              </div>
              <div className="field-group">
                <label htmlFor="studio-max-tool-steps">Max tool steps / turn</label>
                <input
                  id="studio-max-tool-steps"
                  type="number"
                  min={1}
                  max={50}
                  className="text-input"
                  value={maxToolSteps}
                  onChange={(e) => setMaxToolSteps(Math.max(1, Number(e.target.value) || 1))}
                  disabled={busy || !toolsEnabled}
                />
              </div>
              <div className="field-group">
                <label htmlFor="studio-command-timeout">Command timeout (seconds)</label>
                <input
                  id="studio-command-timeout"
                  type="number"
                  min={5}
                  max={600}
                  className="text-input"
                  value={commandTimeout}
                  onChange={(e) => setCommandTimeout(Math.max(5, Number(e.target.value) || 5))}
                  disabled={busy || !toolsEnabled}
                />
              </div>
            </div>

            <div className="studio-actions">
              <button
                type="button"
                className="btn btn-primary"
                disabled={busy}
                onClick={() => void handleSaveSettings()}
              >
                <Save size={14} aria-hidden="true" />
                <span>{busy ? "Saving..." : "Save Settings"}</span>
              </button>
            </div>
          </div>
        )}

        {tab === "library" && (
          <div className="modal-section">
            <div className="studio-library-header">
              <div>
                <div className="modal-section-label" style={{ marginBottom: 2 }}>
                  Intact Rules &amp; Skills Library
                </div>
                <span className="recent-item-path">
                  {library?.library_root ?? "%LOCALAPPDATA%\\noirch\\library"}
                </span>
              </div>
              {onSyncLibrary && (
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={busy || syncingLibrary}
                  onClick={() => void handleSync()}
                >
                  <RefreshCw size={12} aria-hidden="true" />
                  <span>{syncingLibrary ? "Syncing..." : "Sync from Antigravity"}</span>
                </button>
              )}
            </div>

            <p className="muted-note" style={{ margin: 0 }}>
              Checked rules and skills are injected 100% intact into every agent turn. Unchecked
              skills remain available on-demand via the read-only <code>read_skill</code> tool.
            </p>

            <input
              type="search"
              className="text-input"
              value={libraryFilter}
              onChange={(e) => setLibraryFilter(e.target.value)}
              placeholder="Filter rules and skills..."
              aria-label="Filter studio rules and skills"
            />

            {!library ? (
              <p className="muted-note">Library metadata unavailable.</p>
            ) : (
              <div className="studio-library-scroll">
                <div className="library-section-label">
                  Rules ({library.rules.length})
                </div>
                {library.rules
                  .filter((r) => {
                    const q = libraryFilter.trim().toLowerCase();
                    return (
                      !q ||
                      r.name.toLowerCase().includes(q) ||
                      r.id.toLowerCase().includes(q) ||
                      r.category.toLowerCase().includes(q)
                    );
                  })
                  .map((item) => (
                    <label key={item.id} className="library-check-item">
                      <input
                        type="checkbox"
                        checked={activeRules.includes(item.id)}
                        onChange={() =>
                          setActiveRules((prev) =>
                            prev.includes(item.id)
                              ? prev.filter((id) => id !== item.id)
                              : [...prev, item.id],
                          )
                        }
                      />
                      <span className="library-check-meta">
                        <span className="library-check-name">{item.name}</span>
                        <span className="library-check-sub">
                          {item.category} · ~{item.est_tokens} tok · {item.description}
                        </span>
                      </span>
                    </label>
                  ))}

                <div className="library-section-label" style={{ marginTop: 10 }}>
                  Skills ({library.skills.length})
                </div>
                {library.skills
                  .filter((s) => {
                    const q = libraryFilter.trim().toLowerCase();
                    return (
                      !q ||
                      s.name.toLowerCase().includes(q) ||
                      s.id.toLowerCase().includes(q) ||
                      s.category.toLowerCase().includes(q)
                    );
                  })
                  .map((item) => (
                    <label key={item.id} className="library-check-item">
                      <input
                        type="checkbox"
                        checked={activeSkills.includes(item.id)}
                        onChange={() =>
                          setActiveSkills((prev) =>
                            prev.includes(item.id)
                              ? prev.filter((id) => id !== item.id)
                              : [...prev, item.id],
                          )
                        }
                      />
                      <span className="library-check-meta">
                        <span className="library-check-name">{item.id}</span>
                        <span className="library-check-sub">
                          {item.category} · ~{item.est_tokens} tok · {item.description}
                        </span>
                      </span>
                    </label>
                  ))}
              </div>
            )}

            <div className="studio-actions">
              <button
                type="button"
                className="btn btn-primary"
                disabled={busy}
                onClick={() => void handleSaveLibrary()}
              >
                <Save size={14} aria-hidden="true" />
                <span>{busy ? "Saving..." : "Save Rules & Skills"}</span>
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
