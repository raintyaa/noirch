import { normalizeBaseUrl } from "./connection";
import type {
  ApprovalResponse,
  ArtifactContentResponse,
  ArtifactSummary,
  CancelTaskResponse,
  ChannelSummary,
  CreateTaskResponse,
  HealthResponse,
  InitWorkspaceRequest,
  InspectWorkspaceResponse,
  MessageResponse,
  ModelCheckResponse,
  RecentWorkspace,
  RespondApprovalRequest,
  RespondApprovalResponse,
  ResumeTaskResponse,
  TaskResponse,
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
    method: "GET" | "POST",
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

  initWorkspace(payload: InitWorkspaceRequest): Promise<WorkspaceResponse> {
    return this.request<WorkspaceResponse>("POST", "/api/workspaces/init", payload);
  }

  checkModels(): Promise<ModelCheckResponse> {
    return this.request<ModelCheckResponse>("POST", "/api/workspace/check");
  }

  listChannels(): Promise<ChannelSummary[]> {
    return this.request<ChannelSummary[]>("GET", "/api/channels");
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

  createTask(request: string): Promise<CreateTaskResponse> {
    return this.request<CreateTaskResponse>("POST", "/api/tasks", { request });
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
