import { normalizeBaseUrl } from "./connection";
import type {
  AgentDetailResponse,
  ApprovalResponse,
  ArtifactContentResponse,
  ArtifactSummary,
  CancelTaskResponse,
  ChannelSummary,
  ChannelUsageResponse,
  CreateAgentRequest,
  CreateTaskResponse,
  DeleteChannelResponse,
  EventEnvelope,
  GitStatusResponse,
  HealthResponse,
  InitWorkspaceRequest,
  InspectWorkspaceResponse,
  MessageResponse,
  ModelCatalogResponse,
  ModelCheckResponse,
  ProjectFileContentResponse,
  ProjectFilesResponse,
  RecentWorkspace,
  RespondApprovalRequest,
  RespondApprovalResponse,
  ResumeTaskResponse,
  RolePresetResponse,
  SyncLibraryResponse,
  TaskResponse,
  UpdateAgentRequest,
  UpdateWorkspaceSettingsRequest,
  UploadedImageResponse,
  WorkspaceLibraryResponse,
  WorkspaceResponse,
} from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, detail: string) {
    super(`HTTP ${status}: ${detail}`);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export class NoirchClient {
  private readonly baseUrl: string;
  private readonly token: string;

  constructor(baseUrl: string, token: string) {
    this.baseUrl = normalizeBaseUrl(baseUrl);
    this.token = token.trim();
  }

  private async request<T>(
    method: "GET" | "POST" | "PUT" | "DELETE",
    path: string,
    body?: unknown,
  ): Promise<T> {
    const headers: Record<string, string> = {
      Authorization: `Bearer ${this.token}`,
    };
    const init: RequestInit = { method, headers };

    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }

    const response = await fetch(`${this.baseUrl}${path}`, init);
    if (!response.ok) {
      let detail = response.statusText || "Request failed";
      try {
        const parsed = (await response.json()) as { detail?: unknown };
        if (typeof parsed.detail === "string" && parsed.detail.trim()) {
          detail = parsed.detail;
        }
      } catch {
        // Ignore non-JSON error body and keep statusText fallback.
      }
      throw new ApiError(response.status, detail);
    }

    return (await response.json()) as T;
  }

  getHealth(): Promise<HealthResponse> {
    return this.request<HealthResponse>("GET", "/api/health");
  }

  getWorkspace(): Promise<WorkspaceResponse> {
    return this.request<WorkspaceResponse>("GET", "/api/workspace");
  }

  listRecentWorkspaces(): Promise<RecentWorkspace[]> {
    return this.request<RecentWorkspace[]>("GET", "/api/workspaces/recent");
  }

  inspectWorkspace(path: string): Promise<InspectWorkspaceResponse> {
    return this.request<InspectWorkspaceResponse>("POST", "/api/workspaces/inspect", { path });
  }

  openWorkspace(path: string): Promise<WorkspaceResponse> {
    return this.request<WorkspaceResponse>("POST", "/api/workspaces/open", { path });
  }

  openScratchWorkspace(): Promise<WorkspaceResponse> {
    return this.request<WorkspaceResponse>("POST", "/api/workspaces/scratch");
  }

  initWorkspace(payload: InitWorkspaceRequest): Promise<WorkspaceResponse> {
    return this.request<WorkspaceResponse>("POST", "/api/workspaces/init", payload);
  }

  checkModels(): Promise<ModelCheckResponse> {
    return this.request<ModelCheckResponse>("POST", "/api/workspace/check");
  }

  listModels(): Promise<ModelCatalogResponse> {
    return this.request<ModelCatalogResponse>("GET", "/api/models");
  }

  listRolePresets(): Promise<RolePresetResponse[]> {
    return this.request<RolePresetResponse[]>("GET", "/api/workspace/role-presets");
  }

  getWorkspaceLibrary(): Promise<WorkspaceLibraryResponse> {
    return this.request<WorkspaceLibraryResponse>("GET", "/api/workspace/library");
  }

  syncWorkspaceLibrary(): Promise<SyncLibraryResponse> {
    return this.request<SyncLibraryResponse>("POST", "/api/workspace/library/sync");
  }

  getChannelUsage(channelId: string): Promise<ChannelUsageResponse> {
    return this.request<ChannelUsageResponse>(
      "GET",
      `/api/channels/${encodeURIComponent(channelId)}/usage`,
    );
  }

  getAgentDetail(agentId: string): Promise<AgentDetailResponse> {
    return this.request<AgentDetailResponse>(
      "GET",
      `/api/workspace/agents/${encodeURIComponent(agentId)}`,
    );
  }

  createAgent(payload: CreateAgentRequest): Promise<WorkspaceResponse> {
    return this.request<WorkspaceResponse>("POST", "/api/workspace/agents", payload);
  }

  updateAgent(agentId: string, payload: UpdateAgentRequest): Promise<WorkspaceResponse> {
    return this.request<WorkspaceResponse>(
      "PUT",
      `/api/workspace/agents/${encodeURIComponent(agentId)}`,
      payload,
    );
  }

  deleteAgent(agentId: string): Promise<WorkspaceResponse> {
    return this.request<WorkspaceResponse>(
      "DELETE",
      `/api/workspace/agents/${encodeURIComponent(agentId)}`,
    );
  }

  updateWorkspaceSettings(payload: UpdateWorkspaceSettingsRequest): Promise<WorkspaceResponse> {
    return this.request<WorkspaceResponse>("PUT", "/api/workspace/settings", payload);
  }

  listProjectFiles(path = "."): Promise<ProjectFilesResponse> {
    return this.request<ProjectFilesResponse>(
      "GET",
      `/api/workspace/files?path=${encodeURIComponent(path)}`,
    );
  }

  readProjectFile(path: string): Promise<ProjectFileContentResponse> {
    return this.request<ProjectFileContentResponse>(
      "GET",
      `/api/workspace/file?path=${encodeURIComponent(path)}`,
    );
  }

  getGitStatus(): Promise<GitStatusResponse> {
    return this.request<GitStatusResponse>("GET", "/api/workspace/git");
  }

  listChannelEvents(channelId: string): Promise<EventEnvelope[]> {
    return this.request<EventEnvelope[]>(
      "GET",
      `/api/channels/${encodeURIComponent(channelId)}/events`,
    );
  }

  listChannels(): Promise<ChannelSummary[]> {
    return this.request<ChannelSummary[]>("GET", "/api/channels");
  }

  deleteChannel(channelId: string): Promise<DeleteChannelResponse> {
    return this.request<DeleteChannelResponse>(
      "DELETE",
      `/api/channels/${encodeURIComponent(channelId)}`,
    );
  }

  getTranscript(channelId: string): Promise<MessageResponse[]> {
    return this.request<MessageResponse[]>(
      "GET",
      `/api/channels/${encodeURIComponent(channelId)}/transcript`,
    );
  }

  listTasks(channelId?: string): Promise<TaskResponse[]> {
    const query = channelId ? `?channel_id=${encodeURIComponent(channelId)}` : "";
    return this.request<TaskResponse[]>("GET", `/api/tasks${query}`);
  }

  uploadImage(payload: {
    filename: string;
    media_type: string;
    data_base64: string;
  }): Promise<UploadedImageResponse> {
    return this.request<UploadedImageResponse>("POST", "/api/attachments/images", payload);
  }

  attachmentUrl(relPath: string): string {
    return `${this.baseUrl}/api/attachments/file?path=${encodeURIComponent(relPath)}&token=${encodeURIComponent(this.token)}`;
  }

  createTask(
    request: string,
    modelOverride?: string | null,
    channelId?: string | null,
    librarySelection?: {
      active_rules?: string[];
      active_skills?: string[];
      attachments?: string[];
    } | null,
  ): Promise<CreateTaskResponse> {
    const cleanedOverride = modelOverride?.trim();
    const cleanedChannel = channelId?.trim();
    const payload: {
      request: string;
      model_override?: string;
      channel_id?: string;
      active_rules?: string[];
      active_skills?: string[];
      attachments?: string[];
    } = { request };
    if (cleanedOverride) {
      payload.model_override = cleanedOverride;
    }
    if (cleanedChannel) {
      payload.channel_id = cleanedChannel;
    }
    if (librarySelection?.active_rules !== undefined) {
      payload.active_rules = librarySelection.active_rules;
    }
    if (librarySelection?.active_skills !== undefined) {
      payload.active_skills = librarySelection.active_skills;
    }
    if (librarySelection?.attachments && librarySelection.attachments.length > 0) {
      payload.attachments = librarySelection.attachments;
    }
    return this.request<CreateTaskResponse>("POST", "/api/tasks", payload);
  }

  resumeTask(taskId: string): Promise<ResumeTaskResponse> {
    return this.request<ResumeTaskResponse>(
      "POST",
      `/api/tasks/${encodeURIComponent(taskId)}/resume`,
    );
  }

  cancelTask(taskId: string): Promise<CancelTaskResponse> {
    return this.request<CancelTaskResponse>(
      "POST",
      `/api/tasks/${encodeURIComponent(taskId)}/cancel`,
    );
  }

  listPendingApprovals(channelId?: string): Promise<ApprovalResponse[]> {
    const query = channelId ? `?channel_id=${encodeURIComponent(channelId)}` : "";
    return this.request<ApprovalResponse[]>("GET", `/api/approvals/pending${query}`);
  }

  respondApproval(
    approvalId: string,
    payload: RespondApprovalRequest,
  ): Promise<RespondApprovalResponse> {
    return this.request<RespondApprovalResponse>(
      "POST",
      `/api/approvals/${encodeURIComponent(approvalId)}/respond`,
      payload,
    );
  }

  listArtifacts(taskId: string): Promise<ArtifactSummary[]> {
    return this.request<ArtifactSummary[]>(
      "GET",
      `/api/tasks/${encodeURIComponent(taskId)}/artifacts`,
    );
  }

  readArtifact(taskId: string, filename: string): Promise<ArtifactContentResponse> {
    const encodedName = filename
      .split("/")
      .map((part) => encodeURIComponent(part))
      .join("/");
    return this.request<ArtifactContentResponse>(
      "GET",
      `/api/tasks/${encodeURIComponent(taskId)}/artifacts/${encodedName}`,
    );
  }
}
