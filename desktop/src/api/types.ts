export type ApprovalChoice =
  | "approve"
  | "reject"
  | "extend"
  | "finalize_draft"
  | "cancel";

export type ConnectionSource = "tauri" | "env" | "manual";

export interface BackendConnection {
  baseUrl: string;
  token: string;
  source: ConnectionSource;
}

export interface HealthResponse {
  status: string;
  version: string;
  workspace: string;
}

export interface AgentSummary {
  id: string;
  name: string;
  role: string;
  model: string;
  temperature?: number | null;
}

export type ToolPermissionMode = "auto" | "ask" | "deny";

export interface ToolPermissions {
  enabled: boolean;
  read_only: ToolPermissionMode;
  file_write: ToolPermissionMode;
  shell_exec: ToolPermissionMode;
  max_tool_steps_per_turn: number;
  command_timeout_seconds: number;
}

export interface WorkspaceResponse {
  name: string;
  root_dir: string;
  lead_agent_id: string;
  approval_on: string[];
  max_turns_per_task: number;
  max_hops_per_request: number;
  packet_char_budget: number;
  turn_timeout_seconds: number;
  agents: AgentSummary[];
  tools: ToolPermissions;
  is_git_repo?: boolean;
  git_branch?: string | null;
  is_scratch?: boolean;
  outputs_dir?: string;
  active_rules?: string[];
  active_skills?: string[];
}

export interface ModelCheckResponse {
  ok: boolean;
  missing_models: string[];
  error: string | null;
}

export interface CreateTaskRequest {
  request: string;
  model_override?: string | null;
  channel_id?: string | null;
  active_rules?: string[] | null;
  active_skills?: string[] | null;
  attachments?: string[] | null;
}

export interface UploadedImageResponse {
  id: string;
  path: string;
  filename: string;
  media_type: string;
  width: number;
  height: number;
  size_bytes: number;
}

export interface DeleteChannelResponse {
  channel_id: string;
  deleted: boolean;
}

export interface CreateTaskResponse {
  channel_id: string;
  root_task_id: string;
  status: string;
}

export interface ResumeTaskResponse {
  channel_id: string;
  root_task_id: string;
  task_id: string;
  status: string;
}

export interface CancelTaskResponse {
  cancelled_task_ids: string[];
}

export interface ChannelSummary {
  id: string;
  workspace_name: string;
  lead_agent_id: string;
  status: string;
  created_at: string;
  task_count: number;
  pending_approvals: number;
  root_status: string | null;
  title?: string | null;
}

export interface TaskResponse {
  id: string;
  channel_id: string;
  parent_task_id: string | null;
  owner_agent_id: string;
  status: string;
  turn_count: number;
  hop_count: number;
  attempts: number;
  last_error: string | null;
  created_at: string;
  updated_at: string;
  model_override: string | null;
}

export interface MessageResponse {
  id: string;
  channel_id: string;
  task_id: string | null;
  author_kind: string;
  author_id: string;
  author_label: string;
  content: string;
  created_at: string;
}

export interface ProposedArtifact {
  name: string;
  content: string;
}

export interface ApprovalResponse {
  id: string;
  task_id: string;
  agent_id: string;
  action_kind: string;
  summary: string;
  payload: Record<string, unknown>;
  status: string;
  feedback: string | null;
  created_at: string;
  resolved_at: string | null;
}

export interface RespondApprovalRequest {
  choice: ApprovalChoice;
  feedback?: string | null;
  extra_turns?: number;
}

export interface RespondApprovalResponse {
  approval_id: string;
  accepted: boolean;
}

export interface ArtifactSummary {
  name: string;
  size_bytes: number;
}

export interface ArtifactContentResponse {
  name: string;
  content: string;
}

export interface EventEnvelope {
  seq: number;
  event_id: string;
  type: string;
  channel_id: string | null;
  task_id: string | null;
  timestamp: string;
  payload: Record<string, unknown>;
}

export interface LiveStreamState {
  channel_id: string;
  task_id: string;
  agent_id: string;
  model: string;
  text: string;
}

export interface QuotedReply {
  authorId: string;
  authorLabel: string;
  text: string;
}

export type WorkspaceTemplate = "coding" | "general";
export type WorkspaceLayout = "hidden" | "root";

export interface RecentWorkspace {
  name: string;
  path: string;
  last_opened_at: string;
  exists: boolean;
}

export interface InspectWorkspaceResponse {
  path: string;
  exists: boolean;
  is_dir: boolean;
  has_workspace: boolean;
  workspace_name: string | null;
  error: string | null;
}

export interface InitWorkspaceRequest {
  path: string;
  name?: string | null;
  template: WorkspaceTemplate;
  layout: WorkspaceLayout;
  create_dir?: boolean;
}

export interface ModelCatalogResponse {
  models: string[];
  error: string | null;
}

export interface AgentDetailResponse {
  id: string;
  name: string;
  role: string;
  model: string;
  prompt_file: string;
  system_prompt: string;
  temperature?: number | null;
}

export interface RolePresetResponse {
  id: string;
  name: string;
  category: string;
  role: string;
  summary: string;
  system_prompt: string;
}

export interface CreateAgentRequest {
  id: string;
  name: string;
  role: string;
  model: string;
  system_prompt: string;
  temperature?: number | null;
}

export interface UpdateAgentRequest {
  name?: string | null;
  role?: string | null;
  model?: string | null;
  system_prompt?: string | null;
  temperature?: number | null;
}

export interface UpdateWorkspaceSettingsRequest {
  name?: string | null;
  lead_agent_id?: string | null;
  approval_on?: string[] | null;
  max_turns_per_task?: number | null;
  max_hops_per_request?: number | null;
  packet_char_budget?: number | null;
  turn_timeout_seconds?: number | null;
  tools_enabled?: boolean | null;
  tools_read_only?: ToolPermissionMode | null;
  tools_file_write?: ToolPermissionMode | null;
  tools_shell_exec?: ToolPermissionMode | null;
  max_tool_steps_per_turn?: number | null;
  command_timeout_seconds?: number | null;
  active_rules?: string[] | null;
  active_skills?: string[] | null;
}

export interface ProjectFileEntry {
  name: string;
  path: string;
  kind: "file" | "dir" | string;
  size_bytes: number;
}

export interface ProjectFilesResponse {
  path: string;
  entries: ProjectFileEntry[];
}

export interface ProjectFileContentResponse {
  path: string;
  content: string;
  truncated: boolean;
}

export interface GitStatusResponse {
  ok: boolean;
  status: string;
  diff: string | null;
}

export interface LibraryItem {
  id: string;
  name: string;
  kind: "rule" | "skill";
  category: string;
  description: string;
  char_count: number;
  est_tokens: number;
  source: "builtin" | "library" | "workspace";
}

export interface WorkspaceLibraryResponse {
  library_root: string;
  active_rules: string[];
  active_skills: string[];
  rules: LibraryItem[];
  skills: LibraryItem[];
}

export interface SyncLibraryResponse {
  rules_synced: number;
  skills_synced: number;
  library_root: string;
}

export interface ModelUsageSummary {
  model: string;
  turns: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  estimated: boolean;
}

export interface ChannelUsageResponse {
  channel_id: string;
  total_turns: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  has_estimated: boolean;
  last_context_chars: number;
  packet_char_budget: number;
  models: ModelUsageSummary[];
}
