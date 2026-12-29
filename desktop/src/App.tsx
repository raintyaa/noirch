import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { NoirchClient } from "./api/client";
import {
  isTauriRuntime,
  normalizeBaseUrl,
  pickNativeFolder,
  resolveInitialConnection,
} from "./api/connection";
import { EventStreamClient, type EventStreamStatus } from "./api/events";
import type {
  AgentDetailResponse,
  ApprovalResponse,
  BackendConnection,
  ChannelSummary,
  CreateAgentRequest,
  EventEnvelope,
  GitStatusResponse,
  InitWorkspaceRequest,
  InspectWorkspaceResponse,
  MessageResponse,
  ProjectFileContentResponse,
  ProjectFileEntry,
  RecentWorkspace,
  RespondApprovalRequest,
  TaskResponse,
  UpdateAgentRequest,
  UpdateWorkspaceSettingsRequest,
  WorkspaceResponse,
} from "./api/types";
import { Composer } from "./components/Composer";
import { ConnectionBar } from "./components/ConnectionBar";
import {
  type ChannelArtifactItem,
  InspectorPanel,
  type SelectedArtifactState,
} from "./components/InspectorPanel";
import { Sidebar } from "./components/Sidebar";
import { StatusBadge } from "./components/StatusBadge";
import { StudioModal } from "./components/StudioModal";
import { TranscriptView } from "./components/TranscriptView";
import { WorkspaceModal } from "./components/WorkspaceModal";

export interface AppProps {
  initialConnection?: BackendConnection;
  clientFactory?: (baseUrl: string, token: string) => NoirchClient;
  disableWebSocket?: boolean;
  folderPicker?: (initialDir?: string) => Promise<string | null>;
}

interface BannerState {
  tone: "error" | "success" | "amber";
  text: string;
}

function defaultClientFactory(baseUrl: string, token: string): NoirchClient {
  return new NoirchClient(baseUrl, token);
}

export function App({
  initialConnection,
  clientFactory = defaultClientFactory,
  disableWebSocket = false,
  folderPicker,
}: AppProps) {
  const [connection, setConnection] = useState<BackendConnection | null>(
    initialConnection ?? null,
  );
  const [wsStatus, setWsStatus] = useState<EventStreamStatus>("disconnected");
  const [workspace, setWorkspace] = useState<WorkspaceResponse | null>(null);
  const [channels, setChannels] = useState<ChannelSummary[]>([]);
  const [selectedChannelId, setSelectedChannelId] = useState<string | null>(null);
  const [messages, setMessages] = useState<MessageResponse[]>([]);
  const [tasks, setTasks] = useState<TaskResponse[]>([]);
  const [approvals, setApprovals] = useState<ApprovalResponse[]>([]);
  const [artifacts, setArtifacts] = useState<ChannelArtifactItem[]>([]);
  const [selectedArtifact, setSelectedArtifact] = useState<SelectedArtifactState | null>(null);
  const [loadingArtifact, setLoadingArtifact] = useState(false);
  const [submittingRequest, setSubmittingRequest] = useState(false);
  const [checkingModels, setCheckingModels] = useState(false);
  const [banner, setBanner] = useState<BannerState | null>(null);
  const [workspaceModalOpen, setWorkspaceModalOpen] = useState(false);
  const [recentWorkspaces, setRecentWorkspaces] = useState<RecentWorkspace[]>([]);
  const [availableModels, setAvailableModels] = useState<string[]>([]);
  const [modelsError, setModelsError] = useState<string | null>(null);
  const [studioOpen, setStudioOpen] = useState(false);
  const [studioInitialAgentId, setStudioInitialAgentId] = useState<string | null>(null);
  const [channelEvents, setChannelEvents] = useState<EventEnvelope[]>([]);
  const [currentFilesPath, setCurrentFilesPath] = useState(".");
  const [projectFiles, setProjectFiles] = useState<ProjectFileEntry[]>([]);
  const [selectedProjectFile, setSelectedProjectFile] =
    useState<ProjectFileContentResponse | null>(null);
  const [loadingProjectFile, setLoadingProjectFile] = useState(false);
  const [gitStatus, setGitStatus] = useState<GitStatusResponse | null>(null);

  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  const refreshTimerRef = useRef<number | null>(null);
  const selectedChannelRef = useRef<string | null>(null);
  selectedChannelRef.current = selectedChannelId;

  useEffect(() => {
    if (initialConnection) {
      setConnection(initialConnection);
      return;
    }
    let active = true;
    void resolveInitialConnection().then((resolved) => {
      if (active) {
        setConnection(resolved);
      }
    });
    return () => {
      active = false;
    };
  }, [initialConnection]);

  const client = useMemo(() => {
    if (!connection || !connection.token.trim()) {
      return null;
    }
    return clientFactory(connection.baseUrl, connection.token);
  }, [connection, clientFactory]);

  const loadChannelDetails = useCallback(
    async (activeClient: NoirchClient, channelId: string) => {
      const [transcriptRes, tasksRes, approvalsRes, eventsRes] = await Promise.all([
        activeClient.getTranscript(channelId),
        activeClient.listTasks(channelId),
        activeClient.listPendingApprovals(channelId),
        activeClient.listChannelEvents(channelId).catch(() => [] as EventEnvelope[]),
      ]);

      if (selectedChannelRef.current !== channelId) {
        return;
      }

      setMessages(transcriptRes);
      setTasks(tasksRes);
      setApprovals(approvalsRes);
      setChannelEvents(eventsRes);

      const artifactLists = await Promise.all(
        tasksRes.map(async (task) => {
          try {
            const list = await activeClient.listArtifacts(task.id);
            return list.map((item) => ({ ...item, taskId: task.id }));
          } catch {
            return [] as ChannelArtifactItem[];
          }
        }),
      );

      if (selectedChannelRef.current !== channelId) {
        return;
      }

      setArtifacts(artifactLists.flat());
    },
    [],
  );

  const refreshAll = useCallback(
    async (activeClient: NoirchClient, preferredChannelId?: string | null) => {
      try {
        const [wsRes, channelsRes] = await Promise.all([
          activeClient.getWorkspace(),
          activeClient.listChannels(),
        ]);
        setWorkspace(wsRes);
        setChannels(channelsRes);

        const targetChannel =
          preferredChannelId !== undefined
            ? preferredChannelId
            : selectedChannelRef.current &&
                channelsRes.some((c) => c.id === selectedChannelRef.current)
              ? selectedChannelRef.current
              : (channelsRes[0]?.id ?? null);

        if (targetChannel !== selectedChannelRef.current) {
          setSelectedChannelId(targetChannel);
          selectedChannelRef.current = targetChannel;
          setSelectedArtifact(null);
        }

        if (targetChannel) {
          await loadChannelDetails(activeClient, targetChannel);
        } else {
          setMessages([]);
          setTasks([]);
          setApprovals([]);
          setChannelEvents([]);
          setArtifacts([]);
          setSelectedArtifact(null);
        }
      } catch (err) {
        setBanner({
          tone: "error",
          text: err instanceof Error ? err.message : "Failed to communicate with noirch serve.",
        });
      }
    },
    [loadChannelDetails],
  );

  const loadAvailableModels = useCallback(async (activeClient: NoirchClient) => {
    try {
      const catalog = await activeClient.listModels();
      setAvailableModels(catalog.models);
      setModelsError(catalog.error);
    } catch (err) {
      setModelsError(err instanceof Error ? err.message : "Failed loading models.");
    }
  }, []);

  useEffect(() => {
    if (!client) {
      setWorkspace(null);
      setChannels([]);
      setSelectedChannelId(null);
      setMessages([]);
      setTasks([]);
      setApprovals([]);
      setChannelEvents([]);
      setArtifacts([]);
      setSelectedArtifact(null);
      setCurrentFilesPath(".");
      setProjectFiles([]);
      setSelectedProjectFile(null);
      setGitStatus(null);
      setAvailableModels([]);
      setModelsError(null);
      return;
    }
    setBanner(null);
    void refreshAll(client);
    void loadAvailableModels(client);
  }, [client, refreshAll, loadAvailableModels]);

  useEffect(() => {
    if (!client || !connection || disableWebSocket) {
      setWsStatus("disconnected");
      return;
    }
    const stream = new EventStreamClient({
      baseUrl: connection.baseUrl,
      token: connection.token,
      onStatusChange: setWsStatus,
      onEvent: (event) => {
        if (event.type === "workspace_switched") {
          setSelectedChannelId(null);
          selectedChannelRef.current = null;
          setSelectedArtifact(null);
          setMessages([]);
          setTasks([]);
          setApprovals([]);
          setArtifacts([]);
          void refreshAll(client, null);
          return;
        }
        if (refreshTimerRef.current !== null) {
          return;
        }
        refreshTimerRef.current = window.setTimeout(() => {
          refreshTimerRef.current = null;
          void refreshAll(client);
        }, 120);
      },
    });
    stream.start();

    return () => {
      if (refreshTimerRef.current !== null) {
        window.clearTimeout(refreshTimerRef.current);
        refreshTimerRef.current = null;
      }
      stream.stop();
    };
  }, [client, connection, disableWebSocket, refreshAll]);

  const handleSelectChannel = useCallback(
    (channelId: string) => {
      setSelectedChannelId(channelId);
      selectedChannelRef.current = channelId;
      setSelectedArtifact(null);
      if (client) {
        void loadChannelDetails(client, channelId).catch((err: unknown) => {
          setBanner({
            tone: "error",
            text: err instanceof Error ? err.message : "Failed to load channel transcript.",
          });
        });
      }
    },
    [client, loadChannelDetails],
  );

  const handleNewRun = useCallback(() => {
    composerRef.current?.focus();
  }, []);

  const loadRecentWorkspaces = useCallback(async () => {
    if (!client) {
      setRecentWorkspaces([]);
      return;
    }
    try {
      const items = await client.listRecentWorkspaces();
      setRecentWorkspaces(items);
    } catch {
      // Keep existing recent list if request fails transiently.
    }
  }, [client]);

  const handleOpenWorkspaceModal = useCallback(() => {
    setWorkspaceModalOpen(true);
    void loadRecentWorkspaces();
  }, [loadRecentWorkspaces]);

  const handlePickFolder = useCallback(async (): Promise<string | null> => {
    if (folderPicker) {
      return folderPicker(workspace?.root_dir);
    }
    return pickNativeFolder(workspace?.root_dir);
  }, [folderPicker, workspace?.root_dir]);

  const handleInspectWorkspace = useCallback(
    async (path: string): Promise<InspectWorkspaceResponse> => {
      if (!client) {
        throw new Error("Connect to noirch serve before inspecting folders.");
      }
      return client.inspectWorkspace(path);
    },
    [client],
  );

  const resetForWorkspaceSwitch = useCallback(
    async (activeClient: NoirchClient, nextWorkspace: WorkspaceResponse) => {
      setWorkspace(nextWorkspace);
      setSelectedChannelId(null);
      selectedChannelRef.current = null;
      setSelectedArtifact(null);
      setMessages([]);
      setTasks([]);
      setApprovals([]);
      setChannelEvents([]);
      setArtifacts([]);
      setCurrentFilesPath(".");
      setProjectFiles([]);
      setSelectedProjectFile(null);
      setGitStatus(null);
      setWorkspaceModalOpen(false);
      setBanner({
        tone: "success",
        text: `Switched to project '${nextWorkspace.name}'.`,
      });
      await refreshAll(activeClient, null);
      await loadRecentWorkspaces();
    },
    [refreshAll, loadRecentWorkspaces],
  );

  const handleOpenWorkspace = useCallback(
    async (path: string) => {
      if (!client) {
        throw new Error("Connect to noirch serve first.");
      }
      const switched = await client.openWorkspace(path);
      await resetForWorkspaceSwitch(client, switched);
    },
    [client, resetForWorkspaceSwitch],
  );

  const handleInitWorkspace = useCallback(
    async (payload: InitWorkspaceRequest) => {
      if (!client) {
        throw new Error("Connect to noirch serve first.");
      }
      const created = await client.initWorkspace(payload);
      await resetForWorkspaceSwitch(client, created);
    },
    [client, resetForWorkspaceSwitch],
  );

  const handleConnectManual = useCallback((baseUrl: string, token: string) => {
    setConnection({
      baseUrl: normalizeBaseUrl(baseUrl),
      token: token.trim(),
      source: "manual",
    });
  }, []);

  const handleCheckModels = useCallback(async () => {
    if (!client) {
      return;
    }
    setCheckingModels(true);
    try {
      const result = await client.checkModels();
      if (result.ok) {
        setBanner({ tone: "success", text: "All workspace models are available." });
      } else if (result.missing_models.length > 0) {
        setBanner({
          tone: "amber",
          text: `Missing models: ${result.missing_models.join(", ")}`,
        });
      } else {
        setBanner({
          tone: "error",
          text: result.error ?? "Model catalog validation failed.",
        });
      }
    } catch (err) {
      setBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "Model check failed.",
      });
    } finally {
      setCheckingModels(false);
    }
  }, [client]);

  const handleBrowseFiles = useCallback(
    async (path: string) => {
      if (!client) {
        return;
      }
      try {
        const res = await client.listProjectFiles(path);
        setCurrentFilesPath(res.path);
        setProjectFiles(res.entries);
      } catch (err) {
        setBanner({
          tone: "error",
          text: err instanceof Error ? err.message : "Failed to list project files.",
        });
      }
    },
    [client],
  );

  const handleOpenProjectFile = useCallback(
    async (path: string) => {
      if (!client) {
        return;
      }
      setLoadingProjectFile(true);
      try {
        const res = await client.readProjectFile(path);
        setSelectedProjectFile(res);
      } catch (err) {
        setBanner({
          tone: "error",
          text: err instanceof Error ? err.message : "Failed to open project file.",
        });
      } finally {
        setLoadingProjectFile(false);
      }
    },
    [client],
  );

  const handleRefreshGit = useCallback(async () => {
    if (!client) {
      return;
    }
    try {
      const res = await client.getGitStatus();
      setGitStatus(res);
    } catch (err) {
      setBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "Failed to inspect git status.",
      });
    }
  }, [client]);

  const handleOpenStudio = useCallback(
    (agentId?: string) => {
      setStudioInitialAgentId(agentId ?? null);
      setStudioOpen(true);
      if (client) {
        void loadAvailableModels(client);
      }
    },
    [client, loadAvailableModels],
  );

  const handleRefreshModels = useCallback(async () => {
    if (!client) {
      return;
    }
    await loadAvailableModels(client);
  }, [client, loadAvailableModels]);

  const handleGetAgentDetail = useCallback(
    async (agentId: string): Promise<AgentDetailResponse> => {
      if (!client) {
        throw new Error("Connect to noirch serve first.");
      }
      return client.getAgentDetail(agentId);
    },
    [client],
  );

  const handleCreateAgent = useCallback(
    async (payload: CreateAgentRequest) => {
      if (!client) {
        throw new Error("Connect to noirch serve first.");
      }
      const updated = await client.createAgent(payload);
      setWorkspace(updated);
      setBanner({ tone: "success", text: `Added agent '@${payload.id}'.` });
    },
    [client],
  );

  const handleUpdateAgent = useCallback(
    async (agentId: string, payload: UpdateAgentRequest) => {
      if (!client) {
        throw new Error("Connect to noirch serve first.");
      }
      const updated = await client.updateAgent(agentId, payload);
      setWorkspace(updated);
      setBanner({ tone: "success", text: `Updated agent '@${agentId}'.` });
    },
    [client],
  );

  const handleQuickChangeAgentModel = useCallback(
    async (agentId: string, model: string) => {
      if (!client) {
        return;
      }
      try {
        const updated = await client.updateAgent(agentId, { model });
        setWorkspace(updated);
        setBanner({ tone: "success", text: `Switched @${agentId} to ${model}.` });
      } catch (err) {
        setBanner({
          tone: "error",
          text: err instanceof Error ? err.message : "Failed to switch agent model.",
        });
      }
    },
    [client],
  );

  const handleDeleteAgent = useCallback(
    async (agentId: string) => {
      if (!client) {
        throw new Error("Connect to noirch serve first.");
      }
      const updated = await client.deleteAgent(agentId);
      setWorkspace(updated);
      setBanner({ tone: "success", text: `Removed agent '@${agentId}'.` });
    },
    [client],
  );

  const handleUpdateSettings = useCallback(
    async (payload: UpdateWorkspaceSettingsRequest) => {
      if (!client) {
        throw new Error("Connect to noirch serve first.");
      }
      const updated = await client.updateWorkspaceSettings(payload);
      setWorkspace(updated);
      setBanner({ tone: "success", text: "Saved workspace policy and limits." });
    },
    [client],
  );

  const handleSubmitRequest = useCallback(
    async (requestText: string, modelOverride: string | null) => {
      if (!client) {
        setBanner({ tone: "amber", text: "Connect to noirch serve before sending a request." });
        throw new Error("Not connected");
      }
      setSubmittingRequest(true);
      setBanner(null);
      try {
        const created = await client.createTask(requestText, modelOverride);
        await refreshAll(client, created.channel_id);
      } catch (err) {
        const message = err instanceof Error ? err.message : "Failed to start task.";
        setBanner({ tone: "error", text: message });
        throw err;
      } finally {
        setSubmittingRequest(false);
      }
    },
    [client, refreshAll],
  );

  const handleRespondApproval = useCallback(
    async (approvalId: string, payload: RespondApprovalRequest) => {
      if (!client) {
        return;
      }
      await client.respondApproval(approvalId, payload);
      await refreshAll(client);
    },
    [client, refreshAll],
  );

  const handleResumeTask = useCallback(
    async (taskId: string) => {
      if (!client) {
        return;
      }
      try {
        await client.resumeTask(taskId);
        await refreshAll(client);
      } catch (err) {
        setBanner({
          tone: "error",
          text: err instanceof Error ? err.message : "Failed to resume task.",
        });
      }
    },
    [client, refreshAll],
  );

  const handleCancelTask = useCallback(
    async (taskId: string) => {
      if (!client) {
        return;
      }
      try {
        await client.cancelTask(taskId);
        await refreshAll(client);
      } catch (err) {
        setBanner({
          tone: "error",
          text: err instanceof Error ? err.message : "Failed to cancel task.",
        });
      }
    },
    [client, refreshAll],
  );

  const handleOpenArtifact = useCallback(
    async (taskId: string, filename: string) => {
      if (!client) {
        return;
      }
      setLoadingArtifact(true);
      try {
        const artifact = await client.readArtifact(taskId, filename);
        setSelectedArtifact({ taskId, artifact });
      } catch (err) {
        setBanner({
          tone: "error",
          text: err instanceof Error ? err.message : "Failed to read artifact.",
        });
      } finally {
        setLoadingArtifact(false);
      }
    },
    [client],
  );

  const activeChannel = useMemo(
    () => channels.find((c) => c.id === selectedChannelId) ?? null,
    [channels, selectedChannelId],
  );

  return (
    <div className="app-shell">
      <ConnectionBar
        workspace={workspace}
        connection={connection}
        wsStatus={wsStatus}
        checkingModels={checkingModels}
        onCheckModels={() => void handleCheckModels()}
        onConnectManual={handleConnectManual}
      />

      <div className="workbench-grid">
        <Sidebar
          workspace={workspace}
          channels={channels}
          selectedChannelId={selectedChannelId}
          onSelectChannel={handleSelectChannel}
          onNewRun={handleNewRun}
          onOpenWorkspaceModal={handleOpenWorkspaceModal}
        />

        <main className="center-pane">
          <div className="center-header">
            <div className="center-header-title">
              {activeChannel ? (
                <>
                  <span>Channel</span>
                  <code>{activeChannel.id}</code>
                  <StatusBadge status={activeChannel.root_status ?? activeChannel.status} />
                </>
              ) : (
                <span>No channel selected</span>
              )}
            </div>
            {approvals.length > 0 && (
              <span className="pending-pill">{approvals.length} awaiting approval</span>
            )}
          </div>

          {banner && (
            <div className={`banner banner--${banner.tone}`} role="alert">
              <span>{banner.text}</span>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setBanner(null)}
              >
                Dismiss
              </button>
            </div>
          )}

          <TranscriptView
            messages={messages}
            approvals={approvals}
            events={channelEvents}
            hasChannel={Boolean(activeChannel)}
            onRespondApproval={handleRespondApproval}
          />

          <Composer
            agents={workspace?.agents ?? []}
            leadAgentId={workspace?.lead_agent_id}
            models={availableModels}
            disabled={!client}
            submitting={submittingRequest}
            textareaRef={composerRef}
            onRefreshModels={() => void handleRefreshModels()}
            onSubmit={handleSubmitRequest}
          />
        </main>

        <InspectorPanel
          workspace={workspace}
          tasks={tasks}
          models={availableModels}
          artifacts={artifacts}
          selectedArtifact={selectedArtifact}
          loadingArtifact={loadingArtifact}
          currentFilesPath={currentFilesPath}
          projectFiles={projectFiles}
          selectedProjectFile={selectedProjectFile}
          loadingProjectFile={loadingProjectFile}
          gitStatus={gitStatus}
          onBrowseFiles={handleBrowseFiles}
          onOpenProjectFile={handleOpenProjectFile}
          onRefreshGit={handleRefreshGit}
          onResumeTask={handleResumeTask}
          onCancelTask={handleCancelTask}
          onOpenArtifact={handleOpenArtifact}
          onQuickChangeAgentModel={handleQuickChangeAgentModel}
          onOpenStudio={handleOpenStudio}
        />
      </div>

      <WorkspaceModal
        open={workspaceModalOpen}
        activeWorkspacePath={workspace?.root_dir ?? null}
        recentWorkspaces={recentWorkspaces}
        canBrowseNative={Boolean(folderPicker) || isTauriRuntime()}
        onClose={() => setWorkspaceModalOpen(false)}
        onPickFolder={handlePickFolder}
        onInspectWorkspace={handleInspectWorkspace}
        onOpenWorkspace={handleOpenWorkspace}
        onInitWorkspace={handleInitWorkspace}
      />

      <StudioModal
        open={studioOpen}
        workspace={workspace}
        models={availableModels}
        modelsError={modelsError}
        initialAgentId={studioInitialAgentId}
        onClose={() => setStudioOpen(false)}
        onRefreshModels={handleRefreshModels}
        onGetAgentDetail={handleGetAgentDetail}
        onCreateAgent={handleCreateAgent}
        onUpdateAgent={handleUpdateAgent}
        onDeleteAgent={handleDeleteAgent}
        onUpdateSettings={handleUpdateSettings}
      />
    </div>
  );
}
