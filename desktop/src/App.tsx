import { type DragEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ImagePlus } from "lucide-react";
import { NoirchClient } from "./api/client";
import {
  closeWindow,
  getWindowState,
  isTauriRuntime,
  minimizeWindow,
  normalizeBaseUrl,
  pickNativeFolder,
  resolveInitialConnection,
  startDraggingWindow,
  toggleFullscreenWindow,
  toggleMaximizeWindow,
} from "./api/connection";
import { EventStreamClient, type EventStreamStatus } from "./api/events";
import type {
  AgentDetailResponse,
  ApprovalResponse,
  BackendConnection,
  ChannelSummary,
  ChannelUsageResponse,
  CreateAgentRequest,
  EventEnvelope,
  GitStatusResponse,
  InitWorkspaceRequest,
  InspectWorkspaceResponse,
  LiveStreamState,
  MessageResponse,
  ProjectFileContentResponse,
  ProjectFileEntry,
  QuotedReply,
  RecentWorkspace,
  RespondApprovalRequest,
  RolePresetResponse,
  TaskResponse,
  UpdateAgentRequest,
  UpdateWorkspaceSettingsRequest,
  WorkspaceLibraryResponse,
  WorkspaceResponse,
} from "./api/types";
import { Composer } from "./components/Composer";
import { ConnectionBar } from "./components/ConnectionBar";
import {
  type ChannelArtifactItem,
  InspectorPanel,
  type InspectorTab,
  type SelectedArtifactState,
} from "./components/InspectorPanel";
import { Sidebar } from "./components/Sidebar";
import { StudioModal } from "./components/StudioModal";
import { TranscriptView } from "./components/TranscriptView";
import { WorkspaceModal } from "./components/WorkspaceModal";
import { cleanDisplayPath, extractImageFilesFromDataTransfer } from "./utils/format";

export interface AppProps {
  initialConnection?: BackendConnection;
  clientFactory?: (baseUrl: string, token: string) => NoirchClient;
  disableWebSocket?: boolean;
  folderPicker?: (initialDir?: string) => Promise<string | null>;
  showWindowControls?: boolean;
  windowActions?: {
    minimize?: () => void;
    toggleMaximize?: () => void;
    close?: () => void;
    startDrag?: () => void;
  };
}

interface BannerState {
  tone: "error" | "success" | "amber";
  text: string;
}

function defaultClientFactory(baseUrl: string, token: string): NoirchClient {
  return new NoirchClient(baseUrl, token);
}

function pinStorageKey(rootDir: string): string {
  return `noirch.pinned.${cleanDisplayPath(rootDir).toLowerCase()}`;
}

function readPinnedIds(rootDir: string): string[] {
  try {
    const raw = window.localStorage.getItem(pinStorageKey(rootDir));
    if (!raw) {
      return [];
    }
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((v): v is string => typeof v === "string") : [];
  } catch {
    return [];
  }
}

export function App({
  initialConnection,
  clientFactory = defaultClientFactory,
  disableWebSocket = false,
  folderPicker,
  showWindowControls,
  windowActions,
}: AppProps) {
  const [connection, setConnection] = useState<BackendConnection | null>(
    initialConnection ?? null,
  );
  const [wsStatus, setWsStatus] = useState<EventStreamStatus>("disconnected");
  const [workspace, setWorkspace] = useState<WorkspaceResponse | null>(null);
  const [channels, setChannels] = useState<ChannelSummary[]>([]);
  const [selectedChannelId, setSelectedChannelId] = useState<string | null>(null);
  const [pinnedChannelIds, setPinnedChannelIds] = useState<string[]>([]);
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
  const [rolePresets, setRolePresets] = useState<RolePresetResponse[]>([]);
  const [library, setLibrary] = useState<WorkspaceLibraryResponse | null>(null);
  const [draftRules, setDraftRules] = useState<string[]>([]);
  const [draftSkills, setDraftSkills] = useState<string[]>([]);
  const [channelUsage, setChannelUsage] = useState<ChannelUsageResponse | null>(null);
  const [liveStreams, setLiveStreams] = useState<Record<string, LiveStreamState>>({});
  const [stoppingTask, setStoppingTask] = useState(false);
  const [quotedReply, setQuotedReply] = useState<QuotedReply | null>(null);
  const [quotedTargetApprovalId, setQuotedTargetApprovalId] = useState<string | null>(null);
  const [isDraggingImage, setIsDraggingImage] = useState(false);
  const [pendingDroppedImages, setPendingDroppedImages] = useState<File[]>([]);
  const [studioOpen, setStudioOpen] = useState(false);
  const [studioInitialAgentId, setStudioInitialAgentId] = useState<string | null>(null);
  const [channelEvents, setChannelEvents] = useState<EventEnvelope[]>([]);
  const [currentFilesPath, setCurrentFilesPath] = useState(".");
  const [projectFiles, setProjectFiles] = useState<ProjectFileEntry[]>([]);
  const [selectedProjectFile, setSelectedProjectFile] =
    useState<ProjectFileContentResponse | null>(null);
  const [loadingProjectFile, setLoadingProjectFile] = useState(false);
  const [gitStatus, setGitStatus] = useState<GitStatusResponse | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [inspectorOpen, setInspectorOpen] = useState(true);
  const [inspectorTab, setInspectorTab] = useState<InspectorTab>("agents");
  const [windowMaximized, setWindowMaximized] = useState(false);

  const isFramelessDesktop = showWindowControls ?? isTauriRuntime();

  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  const sidebarSearchRef = useRef<HTMLInputElement | null>(null);
  const refreshTimerRef = useRef<number | null>(null);
  const centerDragDepthRef = useRef(0);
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

  useEffect(() => {
    if (!isTauriRuntime()) {
      return;
    }
    let active = true;
    const syncState = () => {
      void getWindowState()
        .then((st) => {
          if (active) {
            setWindowMaximized(st.maximized);
          }
        })
        .catch(() => {
          // Ignore transient IPC errors.
        });
    };
    syncState();
    window.addEventListener("resize", syncState);
    return () => {
      active = false;
      window.removeEventListener("resize", syncState);
    };
  }, []);

  useEffect(() => {
    const handleShortcuts = (event: KeyboardEvent) => {
      if (event.key === "F11" && isTauriRuntime()) {
        event.preventDefault();
        void toggleFullscreenWindow().catch(() => {
          // Ignore fullscreen toggle errors on unsupported hosts.
        });
        return;
      }
      if (!(event.ctrlKey || event.metaKey)) {
        return;
      }
      const key = event.key.toLowerCase();
      if (key === "b") {
        event.preventDefault();
        setSidebarOpen((prev) => !prev);
      } else if (key === "i") {
        event.preventDefault();
        setInspectorOpen((prev) => !prev);
      } else if (key === "k") {
        event.preventDefault();
        setSidebarOpen(true);
        window.setTimeout(() => sidebarSearchRef.current?.focus(), 0);
      }
    };
    window.addEventListener("keydown", handleShortcuts);
    return () => window.removeEventListener("keydown", handleShortcuts);
  }, []);

  const client = useMemo(() => {
    if (!connection || !connection.token.trim()) {
      return null;
    }
    return clientFactory(connection.baseUrl, connection.token);
  }, [connection, clientFactory]);

  const loadRecentWorkspaces = useCallback(async (activeClient?: NoirchClient) => {
    const target = activeClient ?? client;
    if (!target) {
      setRecentWorkspaces([]);
      return;
    }
    try {
      const items = await target.listRecentWorkspaces();
      setRecentWorkspaces(items);
    } catch {
      // Keep existing recent list if request fails transiently.
    }
  }, [client]);

  const loadGitStatus = useCallback(async (activeClient: NoirchClient, isGitRepo?: boolean) => {
    if (!isGitRepo) {
      setGitStatus(null);
      return;
    }
    try {
      const res = await activeClient.getGitStatus();
      setGitStatus(res);
    } catch {
      // Leave previous status untouched on transient error.
    }
  }, []);

  const loadChannelDetails = useCallback(
    async (activeClient: NoirchClient, channelId: string) => {
      const [transcriptRes, tasksRes, approvalsRes, eventsRes, usageRes] = await Promise.all([
        activeClient.getTranscript(channelId),
        activeClient.listTasks(channelId),
        activeClient.listPendingApprovals(channelId),
        activeClient.listChannelEvents(channelId).catch(() => [] as EventEnvelope[]),
        activeClient.getChannelUsage(channelId).catch(() => null),
      ]);

      if (selectedChannelRef.current !== channelId) {
        return;
      }

      setMessages(transcriptRes);
      setTasks(tasksRes);
      setApprovals(approvalsRes);
      setChannelEvents(eventsRes);
      setChannelUsage(usageRes);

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
        setPinnedChannelIds(readPinnedIds(wsRes.root_dir));
        void loadGitStatus(activeClient, wsRes.is_git_repo);
        setDraftRules((prev) => (prev.length > 0 || !wsRes.active_rules ? prev : wsRes.active_rules));
        setDraftSkills((prev) => (prev.length > 0 || !wsRes.active_skills ? prev : wsRes.active_skills));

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
          setChannelUsage(null);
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
    [loadChannelDetails, loadGitStatus],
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

  const loadRolePresets = useCallback(async (activeClient: NoirchClient) => {
    try {
      const presets = await activeClient.listRolePresets();
      setRolePresets(presets);
    } catch {
      // Keep existing presets or empty fallback on transient failure.
    }
  }, []);

  const loadLibrary = useCallback(async (activeClient: NoirchClient) => {
    try {
      const res = await activeClient.getWorkspaceLibrary();
      setLibrary(res);
      setDraftRules(res.active_rules);
      setDraftSkills(res.active_skills);
    } catch {
      // Keep existing library state on transient failure.
    }
  }, []);

  useEffect(() => {
    if (!client) {
      setWorkspace(null);
      setChannels([]);
      setSelectedChannelId(null);
      setPinnedChannelIds([]);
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
      setRolePresets([]);
      setLibrary(null);
      setDraftRules([]);
      setDraftSkills([]);
      setChannelUsage(null);
      setLiveStreams({});
      setStoppingTask(false);
      setQuotedReply(null);
      setQuotedTargetApprovalId(null);
      setRecentWorkspaces([]);
      return;
    }
    setBanner(null);
    void refreshAll(client);
    void loadAvailableModels(client);
    void loadRolePresets(client);
    void loadLibrary(client);
    void loadRecentWorkspaces(client);
  }, [client, refreshAll, loadAvailableModels, loadRolePresets, loadLibrary, loadRecentWorkspaces]);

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
        if (event.type === "stream_snapshot") {
          const rawStreams = Array.isArray(event.payload.streams)
            ? event.payload.streams
            : [];
          const nextMap: Record<string, LiveStreamState> = {};
          for (const item of rawStreams) {
            if (!item || typeof item !== "object") {
              continue;
            }
            const rec = item as Record<string, unknown>;
            const chId = typeof rec.channel_id === "string" ? rec.channel_id : "";
            const taskId = typeof rec.task_id === "string" ? rec.task_id : "";
            const agentId = typeof rec.agent_id === "string" ? rec.agent_id : "";
            const model = typeof rec.model === "string" ? rec.model : "";
            const text = typeof rec.text === "string" ? rec.text : "";
            if (chId && text) {
              nextMap[chId] = {
                channel_id: chId,
                task_id: taskId,
                agent_id: agentId,
                model,
                text,
              };
            }
          }
          setLiveStreams(nextMap);
          return;
        }
        if (event.type === "workspace_switched") {
          setSelectedChannelId(null);
          selectedChannelRef.current = null;
          setSelectedArtifact(null);
          setMessages([]);
          setTasks([]);
          setApprovals([]);
          setArtifacts([]);
          setLiveStreams({});
          void refreshAll(client, null);
          void loadRecentWorkspaces(client);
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
  }, [client, connection, disableWebSocket, refreshAll, loadRecentWorkspaces]);

  useEffect(() => {
    if (
      quotedTargetApprovalId &&
      !approvals.some((a) => a.id === quotedTargetApprovalId)
    ) {
      setQuotedTargetApprovalId(null);
      setQuotedReply(null);
    }
  }, [approvals, quotedTargetApprovalId]);

  const handleQuoteSelection = useCallback(
    (quote: QuotedReply) => {
      const replyableApproval =
        approvals.find((a) => a.action_kind !== "limit_reached") ?? null;
      setQuotedReply(quote);
      setQuotedTargetApprovalId(replyableApproval?.id ?? null);
      if (!replyableApproval) {
        composerRef.current?.focus();
      }
    },
    [approvals],
  );

  const handleClearQuote = useCallback(() => {
    setQuotedReply(null);
    setQuotedTargetApprovalId(null);
  }, []);

  const handleSelectChannel = useCallback(
    (channelId: string) => {
      setSelectedChannelId(channelId);
      selectedChannelRef.current = channelId;
      setSelectedArtifact(null);
      setQuotedReply(null);
      setQuotedTargetApprovalId(null);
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

  const handleTogglePinChannel = useCallback(
    (channelId: string) => {
      if (!workspace) {
        return;
      }
      setPinnedChannelIds((prev) => {
        const next = prev.includes(channelId)
          ? prev.filter((id) => id !== channelId)
          : [channelId, ...prev];
        try {
          window.localStorage.setItem(pinStorageKey(workspace.root_dir), JSON.stringify(next));
        } catch {
          // Ignore storage quota errors in restricted webviews.
        }
        return next;
      });
    },
    [workspace],
  );

  const handleNewRun = useCallback(() => {
    setSelectedChannelId(null);
    selectedChannelRef.current = null;
    setMessages([]);
    setTasks([]);
    setApprovals([]);
    setChannelEvents([]);
    setArtifacts([]);
    setSelectedArtifact(null);
    setQuotedReply(null);
    setQuotedTargetApprovalId(null);
    composerRef.current?.focus();
  }, []);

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
      setChannelUsage(null);
      setLiveStreams({});
      setQuotedReply(null);
      setQuotedTargetApprovalId(null);
      setArtifacts([]);
      setCurrentFilesPath(".");
      setProjectFiles([]);
      setSelectedProjectFile(null);
      setGitStatus(null);
      setWorkspaceModalOpen(false);
      setInspectorTab(nextWorkspace.is_git_repo ? "agents" : "artifacts");
      setBanner({
        tone: "success",
        text: nextWorkspace.is_scratch
          ? "Switched to No Project (scratchpad)."
          : `Switched to project '${nextWorkspace.name}'.`,
      });
      await refreshAll(activeClient, null);
      await loadLibrary(activeClient);
      await loadRecentWorkspaces(activeClient);
    },
    [refreshAll, loadLibrary, loadRecentWorkspaces],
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

  const handleSwitchWorkspaceSafe = useCallback(
    (path: string) => {
      void handleOpenWorkspace(path).catch((err: unknown) => {
        setBanner({
          tone: "error",
          text: err instanceof Error ? err.message : "Failed to switch project.",
        });
      });
    },
    [handleOpenWorkspace],
  );

  const handleOpenScratchWorkspace = useCallback(
    async (startFreshRun: boolean) => {
      if (!client) {
        throw new Error("Connect to noirch serve first.");
      }
      if (workspace?.is_scratch) {
        setWorkspaceModalOpen(false);
        if (startFreshRun) {
          handleNewRun();
        }
        return;
      }
      const switched = await client.openScratchWorkspace();
      await resetForWorkspaceSwitch(client, switched);
      if (startFreshRun) {
        composerRef.current?.focus();
      }
    },
    [client, workspace?.is_scratch, resetForWorkspaceSwitch, handleNewRun],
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
      if (updated.active_rules) {
        setDraftRules(updated.active_rules);
      }
      if (updated.active_skills) {
        setDraftSkills(updated.active_skills);
      }
      setBanner({ tone: "success", text: "Saved workspace policy and limits." });
    },
    [client],
  );

  const handleSyncLibrary = useCallback(async () => {
    if (!client) {
      throw new Error("Connect to noirch serve first.");
    }
    const res = await client.syncWorkspaceLibrary();
    await loadLibrary(client);
    setBanner({
      tone: "success",
      text: `Synced ${res.rules_synced} rules and ${res.skills_synced} skills into local library.`,
    });
  }, [client, loadLibrary]);

  const handleSaveLibraryDefaults = useCallback(async () => {
    if (!client) {
      return;
    }
    try {
      const updated = await client.updateWorkspaceSettings({
        active_rules: draftRules,
        active_skills: draftSkills,
      });
      setWorkspace(updated);
      setBanner({ tone: "success", text: "Saved selected rules & skills as workspace default." });
    } catch (err) {
      setBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "Failed to save default rules & skills.",
      });
    }
  }, [client, draftRules, draftSkills]);

  const handleDeleteChannel = useCallback(
    async (channelId: string) => {
      if (!client) {
        return;
      }
      try {
        await client.deleteChannel(channelId);
        if (workspace) {
          setPinnedChannelIds((prev) => {
            const next = prev.filter((id) => id !== channelId);
            try {
              window.localStorage.setItem(
                pinStorageKey(workspace.root_dir),
                JSON.stringify(next),
              );
            } catch {
              // Ignore storage quota errors in restricted webviews.
            }
            return next;
          });
        }
        const preferred = selectedChannelRef.current === channelId ? undefined : selectedChannelRef.current;
        if (selectedChannelRef.current === channelId) {
          setSelectedChannelId(null);
          selectedChannelRef.current = null;
          setSelectedArtifact(null);
        }
        await refreshAll(client, preferred);
      } catch (err) {
        setBanner({
          tone: "error",
          text: err instanceof Error ? err.message : "Failed to delete channel.",
        });
      }
    },
    [client, workspace, refreshAll],
  );

  const handleUploadImage = useCallback(
    async (file: File) => {
      if (!client) {
        throw new Error("Connect to noirch serve before uploading images.");
      }
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => {
          if (typeof reader.result === "string") {
            resolve(reader.result);
          } else {
            reject(new Error("Failed to read image data."));
          }
        };
        reader.onerror = () => reject(new Error("Failed to read image file."));
        reader.readAsDataURL(file);
      });
      return client.uploadImage({
        filename: file.name || "pasted-image.png",
        media_type: file.type || "image/png",
        data_base64: dataUrl,
      });
    },
    [client],
  );

  const handleSubmitRequest = useCallback(
    async (
      requestText: string,
      modelOverride: string | null,
      attachments?: string[],
    ) => {
      if (!client) {
        setBanner({ tone: "amber", text: "Connect to noirch serve before sending a request." });
        throw new Error("Not connected");
      }
      setSubmittingRequest(true);
      setBanner(null);
      try {
        const created = await client.createTask(
          requestText,
          modelOverride,
          selectedChannelRef.current,
          library || attachments?.length
            ? {
                ...(library ? { active_rules: draftRules, active_skills: draftSkills } : {}),
                ...(attachments?.length ? { attachments } : {}),
              }
            : null,
        );
        await refreshAll(client, created.channel_id);
      } catch (err) {
        const message = err instanceof Error ? err.message : "Failed to start task.";
        setBanner({ tone: "error", text: message });
        throw err;
      } finally {
        setSubmittingRequest(false);
      }
    },
    [client, refreshAll, library, draftRules, draftSkills],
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

  const activeWorkingTask = useMemo(() => {
    const pendingTaskIds = new Set(approvals.map((a) => a.task_id));
    return (
      tasks.find(
        (t) =>
          (t.status === "running" || t.status === "queued") &&
          !pendingTaskIds.has(t.id),
      ) ?? null
    );
  }, [tasks, approvals]);

  const activeLiveStream = useMemo(() => {
    if (!selectedChannelId) {
      return null;
    }
    const stream = liveStreams[selectedChannelId] ?? null;
    if (!stream) {
      return null;
    }
    if (activeWorkingTask && stream.task_id && stream.task_id !== activeWorkingTask.id) {
      return null;
    }
    if (!activeWorkingTask && tasks.length > 0) {
      return null;
    }
    return stream;
  }, [selectedChannelId, liveStreams, activeWorkingTask, tasks.length]);

  const handleStopActiveRun = useCallback(async () => {
    if (!client || !activeWorkingTask) {
      return;
    }
    const activeChannelId = selectedChannelRef.current;
    setStoppingTask(true);
    try {
      await client.cancelTask(activeWorkingTask.id);
      if (activeChannelId) {
        setLiveStreams((prev) => {
          const next = { ...prev };
          delete next[activeChannelId];
          return next;
        });
      }
      await refreshAll(client);
    } catch (err) {
      setBanner({
        tone: "error",
        text: err instanceof Error ? err.message : "Failed to stop active agent.",
      });
    } finally {
      setStoppingTask(false);
    }
  }, [client, activeWorkingTask, refreshAll]);

  const gridClass = [
    "workbench-grid",
    !sidebarOpen ? "workbench-grid--no-sidebar" : "",
    !inspectorOpen ? "workbench-grid--no-inspector" : "",
  ]
    .filter(Boolean)
    .join(" ");

  useEffect(() => {
    const preventFileNav = (event: globalThis.DragEvent) => {
      if (event.dataTransfer?.types && Array.from(event.dataTransfer.types).includes("Files")) {
        event.preventDefault();
      }
    };
    window.addEventListener("dragover", preventFileNav);
    window.addEventListener("drop", preventFileNav);
    return () => {
      window.removeEventListener("dragover", preventFileNav);
      window.removeEventListener("drop", preventFileNav);
    };
  }, []);

  const hasOpenModal = workspaceModalOpen || studioOpen;

  const hasDraggedFiles = (event: DragEvent<HTMLElement>) =>
    Boolean(event.dataTransfer?.types && Array.from(event.dataTransfer.types).includes("Files"));

  const handleCenterDragEnter = (event: DragEvent<HTMLElement>) => {
    if (!client || hasOpenModal || !hasDraggedFiles(event)) {
      return;
    }
    event.preventDefault();
    centerDragDepthRef.current += 1;
    setIsDraggingImage(true);
  };

  const handleCenterDragOver = (event: DragEvent<HTMLElement>) => {
    if (!client || hasOpenModal || !hasDraggedFiles(event)) {
      return;
    }
    event.preventDefault();
    if (event.dataTransfer) {
      event.dataTransfer.dropEffect = "copy";
    }
  };

  const handleCenterDragLeave = (event: DragEvent<HTMLElement>) => {
    if (!isDraggingImage) {
      return;
    }
    event.preventDefault();
    centerDragDepthRef.current = Math.max(0, centerDragDepthRef.current - 1);
    if (centerDragDepthRef.current === 0) {
      setIsDraggingImage(false);
    }
  };

  const handleCenterDrop = (event: DragEvent<HTMLElement>) => {
    if (!client || hasOpenModal || !hasDraggedFiles(event)) {
      return;
    }
    event.preventDefault();
    centerDragDepthRef.current = 0;
    setIsDraggingImage(false);
    const imageFiles = extractImageFilesFromDataTransfer(event.dataTransfer);
    if (imageFiles.length > 0) {
      setPendingDroppedImages(imageFiles);
    }
  };

  return (
    <div className={`app-shell ${hasOpenModal ? "app-shell--modal-open" : ""}`}>
      <ConnectionBar
        workspace={workspace}
        activeChannel={activeChannel}
        connection={connection}
        wsStatus={wsStatus}
        sidebarOpen={sidebarOpen}
        inspectorOpen={inspectorOpen}
        showWindowControls={isFramelessDesktop}
        isMaximized={windowMaximized}
        onToggleSidebar={() => setSidebarOpen((prev) => !prev)}
        onToggleInspector={() => setInspectorOpen((prev) => !prev)}
        onOpenStudio={() => handleOpenStudio()}
        onConnectManual={handleConnectManual}
        onStartDrag={() => {
          if (windowActions?.startDrag) {
            windowActions.startDrag();
          } else {
            void startDraggingWindow();
          }
        }}
        onMinimize={() => {
          if (windowActions?.minimize) {
            windowActions.minimize();
          } else {
            void minimizeWindow();
          }
        }}
        onToggleMaximize={() => {
          if (windowActions?.toggleMaximize) {
            windowActions.toggleMaximize();
          } else {
            void toggleMaximizeWindow()
              .then((next) => setWindowMaximized(next))
              .catch(() => {
                // Ignore maximize errors outside native desktop hosts.
              });
          }
        }}
        onCloseWindow={() => {
          if (windowActions?.close) {
            windowActions.close();
          } else {
            void closeWindow();
          }
        }}
      />

      <div className={gridClass}>
        {sidebarOpen && (
          <Sidebar
            workspace={workspace}
            recentWorkspaces={recentWorkspaces}
            channels={channels}
            selectedChannelId={selectedChannelId}
            pinnedChannelIds={pinnedChannelIds}
            checkingModels={checkingModels}
            searchInputRef={sidebarSearchRef}
            onSelectChannel={handleSelectChannel}
            onTogglePinChannel={handleTogglePinChannel}
            onDeleteChannel={handleDeleteChannel}
            onNewRun={handleNewRun}
            onSwitchToScratch={() => {
              void handleOpenScratchWorkspace(false).catch((err: unknown) => {
                setBanner({
                  tone: "error",
                  text: err instanceof Error ? err.message : "Failed to switch to No Project.",
                });
              });
            }}
            onNewNoProjectRun={() => {
              void handleOpenScratchWorkspace(true).catch((err: unknown) => {
                setBanner({
                  tone: "error",
                  text: err instanceof Error ? err.message : "Failed to start No Project run.",
                });
              });
            }}
            onOpenWorkspaceModal={handleOpenWorkspaceModal}
            onSwitchWorkspace={handleSwitchWorkspaceSafe}
            onOpenStudio={() => handleOpenStudio()}
            onCheckModels={() => void handleCheckModels()}
          />
        )}

        <main
          className="center-pane"
          onDragEnter={handleCenterDragEnter}
          onDragOver={handleCenterDragOver}
          onDragLeave={handleCenterDragLeave}
          onDrop={handleCenterDrop}
        >
          {isDraggingImage && (
            <div className="center-drop-overlay" aria-hidden="true">
              <div className="center-drop-card">
                <ImagePlus size={28} />
                <strong>Drop image(s) to attach</strong>
                <span>PNG, JPG, WebP, or GIF · sharp up to 1920 px</span>
              </div>
            </div>
          )}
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
            workspace={workspace}
            tasks={tasks}
            messages={messages}
            approvals={approvals}
            events={channelEvents}
            channelUsage={channelUsage}
            liveStream={activeLiveStream}
            quotedReply={quotedReply}
            quotedApprovalId={quotedTargetApprovalId}
            hasChannel={Boolean(activeChannel)}
            submitting={submittingRequest}
            onSelectAgent={() => {
              setInspectorOpen(true);
              setInspectorTab("agents");
            }}
            onOpenUsage={() => {
              setInspectorOpen(true);
              setInspectorTab("usage");
            }}
            onQuoteSelection={handleQuoteSelection}
            onClearQuote={handleClearQuote}
            resolveAttachmentUrl={client ? (p) => client.attachmentUrl(p) : undefined}
            onRespondApproval={handleRespondApproval}
          />

          <Composer
            workspace={workspace}
            agents={workspace?.agents ?? []}
            leadAgentId={workspace?.lead_agent_id}
            models={availableModels}
            library={library}
            selectedRules={draftRules}
            selectedSkills={draftSkills}
            isFollowup={Boolean(activeChannel)}
            disabled={!client}
            submitting={submittingRequest}
            isWorking={Boolean(activeWorkingTask) || submittingRequest}
            stopping={stoppingTask}
            quotedReply={quotedTargetApprovalId ? null : quotedReply}
            textareaRef={composerRef}
            onOpenWorkspaceModal={handleOpenWorkspaceModal}
            onOpenStudio={() => handleOpenStudio()}
            onRefreshModels={() => void handleRefreshModels()}
            onChangeLibrarySelection={(rules, skills) => {
              setDraftRules(rules);
              setDraftSkills(skills);
            }}
            onSaveLibraryDefaults={handleSaveLibraryDefaults}
            onClearQuote={handleClearQuote}
            onStop={activeWorkingTask ? () => void handleStopActiveRun() : undefined}
            onUploadImage={client ? handleUploadImage : undefined}
            resolveAttachmentUrl={client ? (p) => client.attachmentUrl(p) : undefined}
            disableGlobalPaste={hasOpenModal}
            pendingImageFiles={pendingDroppedImages}
            onConsumePendingImageFiles={() => setPendingDroppedImages([])}
            onSubmit={handleSubmitRequest}
          />
        </main>

        {inspectorOpen && (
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
            channelUsage={channelUsage}
            activeTab={inspectorTab}
            onTabChange={setInspectorTab}
            onBrowseFiles={handleBrowseFiles}
            onOpenProjectFile={handleOpenProjectFile}
            onRefreshGit={handleRefreshGit}
            onResumeTask={handleResumeTask}
            onCancelTask={handleCancelTask}
            onOpenArtifact={handleOpenArtifact}
            onQuickChangeAgentModel={handleQuickChangeAgentModel}
            onOpenStudio={handleOpenStudio}
          />
        )}
      </div>

      <WorkspaceModal
        open={workspaceModalOpen}
        activeWorkspacePath={workspace?.root_dir ?? null}
        isScratchActive={Boolean(workspace?.is_scratch)}
        activeOutputsDir={workspace?.is_scratch ? (workspace.outputs_dir ?? null) : null}
        recentWorkspaces={recentWorkspaces}
        canBrowseNative={Boolean(folderPicker) || isTauriRuntime()}
        onClose={() => setWorkspaceModalOpen(false)}
        onPickFolder={handlePickFolder}
        onInspectWorkspace={handleInspectWorkspace}
        onOpenWorkspace={handleOpenWorkspace}
        onOpenScratch={() => handleOpenScratchWorkspace(false)}
        onInitWorkspace={handleInitWorkspace}
      />

      <StudioModal
        open={studioOpen}
        workspace={workspace}
        models={availableModels}
        modelsError={modelsError}
        rolePresets={rolePresets}
        library={library}
        initialAgentId={studioInitialAgentId}
        onClose={() => setStudioOpen(false)}
        onRefreshModels={handleRefreshModels}
        onSyncLibrary={handleSyncLibrary}
        onGetAgentDetail={handleGetAgentDetail}
        onCreateAgent={handleCreateAgent}
        onUpdateAgent={handleUpdateAgent}
        onDeleteAgent={handleDeleteAgent}
        onUpdateSettings={handleUpdateSettings}
      />
    </div>
  );
}
