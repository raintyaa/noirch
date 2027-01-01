import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { NoirchClient } from "./api/client";
import type {
  ApprovalResponse,
  ChannelSummary,
  MessageResponse,
  TaskResponse,
  WorkspaceResponse,
} from "./api/types";
import { App } from "./App";

const WORKSPACE_GIT: WorkspaceResponse = {
  name: "demo-workspace",
  root_dir: "D:\\demo",
  lead_agent_id: "strategist",
  approval_on: ["finalize"],
  max_turns_per_task: 8,
  max_hops_per_request: 6,
  packet_char_budget: 12000,
  turn_timeout_seconds: 120,
  is_git_repo: true,
  git_branch: "main",
  agents: [
    {
      id: "strategist",
      name: "Strategist",
      role: "Leads planning and final drafts",
      model: "ag/gemini-4-neon-high",
    },
    {
      id: "critic",
      name: "Critic",
      role: "Reviews drafts for gaps",
      model: "ag/claude-sonnet-5-5",
    },
  ],
  tools: {
    enabled: true,
    read_only: "auto",
    file_write: "ask",
    shell_exec: "ask",
    max_tool_steps_per_turn: 12,
    command_timeout_seconds: 60,
  },
};

const WORKSPACE_NON_GIT: WorkspaceResponse = {
  ...WORKSPACE_GIT,
  name: "kuliah-keamanan-jaringan",
  root_dir: "D:\\kuliah\\keamanan-jaringan",
  is_git_repo: false,
  git_branch: null,
};

const WORKSPACE_SCRATCH: WorkspaceResponse = {
  ...WORKSPACE_NON_GIT,
  name: "No Project",
  root_dir: "C:\\Users\\User\\AppData\\Local\\noirch\\scratch",
  is_scratch: true,
  outputs_dir: "C:\\Users\\User\\AppData\\Local\\noirch\\scratch\\outputs",
};

const CHANNELS: ChannelSummary[] = [
  {
    id: "ch-alpha",
    workspace_name: "demo-workspace",
    lead_agent_id: "strategist",
    status: "open",
    created_at: "2026-12-28T08:00:00Z",
    task_count: 1,
    pending_approvals: 1,
    root_status: "waiting_approval",
    title: "Launch checklist draft",
  },
];

const TASKS: TaskResponse[] = [
  {
    id: "task-root",
    channel_id: "ch-alpha",
    parent_task_id: null,
    owner_agent_id: "strategist",
    status: "waiting_approval",
    turn_count: 2,
    hop_count: 1,
    attempts: 1,
    last_error: null,
    created_at: "2026-12-28T08:00:00Z",
    updated_at: "2026-12-28T08:02:00Z",
    model_override: null,
  },
];

const MESSAGES: MessageResponse[] = [
  {
    id: "msg-1",
    channel_id: "ch-alpha",
    task_id: "task-root",
    author_kind: "human",
    author_id: "human",
    author_label: "[Human]",
    content: "Draft a short launch checklist.",
    created_at: "2026-12-28T08:00:00Z",
  },
  {
    id: "msg-2",
    channel_id: "ch-alpha",
    task_id: "task-root",
    author_kind: "agent",
    author_id: "strategist",
    author_label: "[Teammate Strategist]",
    content: "Proposed checklist is ready for review.",
    created_at: "2026-12-28T08:02:00Z",
  },
  {
    id: "msg-3",
    channel_id: "ch-alpha",
    task_id: "task-root",
    author_kind: "agent",
    author_id: "critic",
    author_label: "[Teammate Critic]",
    content: "Looks concise. Consider adding rollback checks.",
    created_at: "2026-12-28T08:03:00Z",
  },
];

const APPROVALS: ApprovalResponse[] = [
  {
    id: "apr-1",
    task_id: "task-root",
    agent_id: "strategist",
    action_kind: "finalize",
    summary: "Ready to write checklist.md",
    payload: {
      artifacts: [
        {
          name: "checklist.md",
          content: "# Launch Checklist\n- Verify backups\n- Announce release",
        },
      ],
    },
    status: "pending",
    feedback: null,
    created_at: "2026-12-28T08:02:00Z",
    resolved_at: null,
  },
];

function buildFakeClient(workspaceOverride: WorkspaceResponse = WORKSPACE_GIT) {
  const createTask = vi.fn().mockResolvedValue({
    channel_id: "ch-alpha",
    root_task_id: "task-new",
    status: "queued",
  });
  const respondApproval = vi.fn().mockResolvedValue({
    approval_id: "apr-1",
    accepted: true,
  });
  const deleteChannel = vi.fn().mockResolvedValue({
    channel_id: "ch-alpha",
    deleted: true,
  });
  const listArtifacts = vi.fn().mockResolvedValue([
    { name: "checklist.md", size_bytes: 54 },
  ]);
  const readArtifact = vi.fn().mockResolvedValue({
    name: "checklist.md",
    content: "# Saved Launch Checklist\n- Shipped",
  });
  const listRecentWorkspaces = vi.fn().mockResolvedValue([
    {
      name: "demo-workspace",
      path: "D:\\demo",
      last_opened_at: "2026-12-29T08:00:00Z",
      exists: true,
    },
    {
      name: "kuliah-metopen",
      path: "D:\\kuliah\\metopen",
      last_opened_at: "2026-12-27T08:00:00Z",
      exists: true,
    },
  ]);
  const inspectWorkspace = vi.fn().mockResolvedValue({
    path: "D:\\projects\\new-coding-app",
    exists: true,
    is_dir: true,
    has_workspace: false,
    workspace_name: null,
    error: null,
  });
  const initWorkspace = vi.fn().mockResolvedValue({
    ...WORKSPACE_GIT,
    name: "new-coding-app",
    root_dir: "D:\\projects\\new-coding-app",
  });
  const listModels = vi.fn().mockResolvedValue({
    models: ["ag/gemini-4-neon-high", "ag/claude-sonnet-5-5", "cx/gpt-6-luna"],
    error: null,
  });
  const listRolePresets = vi.fn().mockResolvedValue([
    {
      id: "strategist",
      name: "Strategist",
      category: "Strategy & Product",
      role: "Leads planning and final drafts",
      summary: "Plans approach",
      system_prompt: "You are the Strategist.",
    },
    {
      id: "critic",
      name: "Critic",
      category: "Strategy & Product",
      role: "Reviews drafts for gaps",
      summary: "Challenges assumptions",
      system_prompt: "You are the Critic.",
    },
    {
      id: "scriptwriter",
      name: "Scriptwriter",
      category: "Design & Content",
      role: "Writes short-form scripts, voiceovers, and crisp copy",
      summary: "Crafts hooks, beats, and engaging copy",
      system_prompt: "You are the Scriptwriter. Respond with a single JSON object.",
    },
    {
      id: "coder",
      name: "Software Engineer",
      category: "Engineering",
      role: "Implements clean, minimal, tested code changes",
      summary: "Writes code and verifies with tests",
      system_prompt: "You are the Software Engineer.",
    },
  ]);
  const getAgentDetail = vi.fn().mockResolvedValue({
    id: "strategist",
    name: "Strategist",
    role: "Leads planning and final drafts",
    model: "ag/gemini-4-neon-high",
    prompt_file: "agents/strategist.md",
    system_prompt: "You are Strategist.",
  });
  const createAgent = vi.fn().mockResolvedValue(workspaceOverride);
  const updateAgent = vi.fn().mockResolvedValue(workspaceOverride);
  const deleteAgent = vi.fn().mockResolvedValue(workspaceOverride);
  const updateWorkspaceSettings = vi.fn().mockResolvedValue(workspaceOverride);
  const listProjectFiles = vi.fn().mockResolvedValue({
    path: ".",
    entries: [
      { name: "hello.py", path: "hello.py", kind: "file", size_bytes: 18 },
    ],
  });
  const readProjectFile = vi.fn().mockResolvedValue({
    path: "hello.py",
    content: "print('hello noirch')\n",
    truncated: false,
  });
  const getGitStatus = vi.fn().mockResolvedValue({
    ok: true,
    status: "## main\n M hello.py",
    diff: "--- a/hello.py\n+++ b/hello.py\n@@ -1 +1 @@\n-old\n+new\n",
  });
  const listChannelEvents = vi.fn().mockResolvedValue([]);
  const getWorkspaceLibrary = vi.fn().mockResolvedValue({
    library_root: "C:\\Users\\User\\AppData\\Local\\noirch\\library",
    active_rules: ["builtin:natural-team", "builtin:token-saver"],
    active_skills: [],
    rules: [
      {
        id: "builtin:natural-team",
        name: "Natural Team Discussion & Luwes Tone",
        kind: "rule",
        category: "Built-in",
        description: "Conversational luwes tone and debate.",
        char_count: 600,
        est_tokens: 150,
        source: "builtin",
      },
      {
        id: "no-ai-slop",
        name: "No AI Slop",
        kind: "rule",
        category: "Token & Writing",
        description: "Avoid AI filler and clichés.",
        char_count: 2400,
        est_tokens: 600,
        source: "library",
      },
    ],
    skills: [
      {
        id: "caveman",
        name: "caveman",
        kind: "skill",
        category: "Token & Writing",
        description: "Compact output tokens.",
        char_count: 4000,
        est_tokens: 1000,
        source: "library",
      },
      {
        id: "remotion-best-practices",
        name: "remotion-best-practices",
        kind: "skill",
        category: "Video & Animation",
        description: "Best practices for Remotion video.",
        char_count: 3200,
        est_tokens: 800,
        source: "library",
      },
    ],
  });
  const syncWorkspaceLibrary = vi.fn().mockResolvedValue({
    rules_synced: 4,
    skills_synced: 40,
    library_root: "C:\\Users\\User\\AppData\\Local\\noirch\\library",
  });
  const getChannelUsage = vi.fn().mockResolvedValue({
    channel_id: "ch-alpha",
    total_turns: 3,
    prompt_tokens: 4200,
    completion_tokens: 900,
    total_tokens: 5100,
    has_estimated: false,
    last_context_chars: 12000,
    packet_char_budget: 60000,
    models: [
      {
        model: "ag/gemini-4-neon-high",
        turns: 2,
        prompt_tokens: 2800,
        completion_tokens: 600,
        total_tokens: 3400,
        estimated: false,
      },
      {
        model: "ag/claude-sonnet-5-5",
        turns: 1,
        prompt_tokens: 1400,
        completion_tokens: 300,
        total_tokens: 1700,
        estimated: false,
      },
    ],
  });

  const openScratchWorkspace = vi.fn().mockResolvedValue(WORKSPACE_SCRATCH);
  const cancelTask = vi.fn().mockResolvedValue({ cancelled_task_ids: ["task-root"] });
  const uploadImage = vi.fn().mockResolvedValue({
    id: "img-abc123",
    path: ".noirch/attachments/img-abc123.png",
    filename: "frame.png",
    media_type: "image/png",
    width: 1080,
    height: 1920,
    size_bytes: 1234,
  });
  const attachmentUrl = vi.fn(
    (relPath: string) =>
      `http://127.0.0.1:8765/api/attachments/file?path=${encodeURIComponent(relPath)}&token=test-token`,
  );
  const client = {
    getHealth: vi.fn().mockResolvedValue({
      status: "ok",
      version: "0.1.0",
      workspace: workspaceOverride.name,
    }),
    getWorkspace: vi.fn().mockResolvedValue(workspaceOverride),
    listRecentWorkspaces,
    inspectWorkspace,
    openWorkspace: vi.fn().mockResolvedValue(workspaceOverride),
    openScratchWorkspace,
    initWorkspace,
    listModels,
    listRolePresets,
    getWorkspaceLibrary,
    syncWorkspaceLibrary,
    getChannelUsage,
    getAgentDetail,
    createAgent,
    updateAgent,
    deleteAgent,
    updateWorkspaceSettings,
    listProjectFiles,
    readProjectFile,
    getGitStatus,
    listChannelEvents,
    checkModels: vi.fn().mockResolvedValue({ ok: true, missing_models: [], error: null }),
    listChannels: vi.fn().mockResolvedValue(CHANNELS),
    deleteChannel,
    getTranscript: vi.fn().mockResolvedValue(MESSAGES),
    listTasks: vi.fn().mockResolvedValue(TASKS),
    createTask,
    resumeTask: vi.fn().mockResolvedValue({
      channel_id: "ch-alpha",
      root_task_id: "task-root",
      task_id: "task-root",
      status: "running",
    }),
    cancelTask,
    uploadImage,
    attachmentUrl,
    listPendingApprovals: vi.fn().mockResolvedValue(APPROVALS),
    respondApproval,
    listArtifacts,
    readArtifact,
  } as unknown as NoirchClient;

  return {
    client,
    createTask,
    cancelTask,
    uploadImage,
    deleteChannel,
    respondApproval,
    readArtifact,
    inspectWorkspace,
    openScratchWorkspace,
    initWorkspace,
    createAgent,
    updateAgent,
  };
}

describe("App workbench (Warm Graphite Studio)", () => {
  it("renders group-chat avatars, handoff divider, approvals, custom model popover, and artifacts", async () => {
    const { client, createTask, respondApproval, readArtifact } = buildFakeClient();

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getAllByText("demo-workspace").length).toBeGreaterThan(0);
    });

    // Human-readable channel title in sidebar and breadcrumb.
    expect(screen.getAllByText("Launch checklist draft").length).toBeGreaterThan(0);

    // Group-chat handoff and provider avatars render cleanly.
    expect(screen.getByText("Handoff → @critic")).toBeInTheDocument();
    expect(screen.getByText(/replying to @strategist/i)).toBeInTheDocument();
    expect(screen.getByText("Approval Required · Finalize Draft")).toBeInTheDocument();

    // Expand proposed artifact preview inside the inline approval card before approving.
    fireEvent.click(screen.getByRole("button", { name: /checklist\.md/i }));
    expect(screen.getByText(/# Launch Checklist/)).toBeInTheDocument();

    // Inline feedback + reject flow.
    fireEvent.change(screen.getByLabelText("Rejection feedback"), {
      target: { value: "Add rollback step." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));

    await waitFor(() => {
      expect(respondApproval).toHaveBeenCalledWith("apr-1", {
        choice: "reject",
        feedback: "Add rollback step.",
      });
    });

    // Approve flow.
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => {
      expect(respondApproval).toHaveBeenCalledWith("apr-1", { choice: "approve" });
    });

    // Custom ModelPicker popover in composer.
    fireEvent.click(screen.getByLabelText("Task model override"));
    const listbox = screen.getByRole("listbox", { name: "Task model override" });
    fireEvent.click(within(listbox).getByRole("option", { name: "cx/gpt-6-luna" }));

    fireEvent.click(screen.getByRole("button", { name: "@strategist" }));
    const textarea = screen.getByLabelText("Task request");
    fireEvent.change(textarea, {
      target: { value: "@strategist Prepare release notes" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => {
      expect(createTask).toHaveBeenCalledWith(
        "@strategist Prepare release notes",
        "cx/gpt-6-luna",
        "ch-alpha",
        { active_rules: ["builtin:natural-team", "builtin:token-saver"], active_skills: [] },
      );
    });

    // Git tab is visible on Git repos; Artifacts tab previews saved artifact.
    expect(screen.getByRole("tab", { name: "Git" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Artifacts" }));
    await waitFor(() => {
      expect(screen.getByText("54 B")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByText("54 B"));

    await waitFor(() => {
      expect(readArtifact).toHaveBeenCalledWith("task-root", "checklist.md");
      expect(screen.getByText(/# Saved Launch Checklist/)).toBeInTheDocument();
    });
  });

  it("hides Git branch chip, Git tab, and Git Changes summary on non-Git college workspaces", async () => {
    const { client } = buildFakeClient(WORKSPACE_NON_GIT);

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getAllByText("kuliah-keamanan-jaringan").length).toBeGreaterThan(0);
    });

    expect(screen.queryByRole("tab", { name: "Git" })).not.toBeInTheDocument();
    expect(screen.queryByText("Git Changes")).not.toBeInTheDocument();
    expect(screen.queryByTitle("Active Git branch")).not.toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Artifacts" })).toBeInTheDocument();
  });

  it("opens WorkspaceModal, browses a folder, and initializes a new coding project", async () => {
    const { client, inspectWorkspace, initWorkspace } = buildFakeClient();
    const folderPicker = vi.fn().mockResolvedValue("D:\\projects\\new-coding-app");

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        folderPicker={folderPicker}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getAllByText("demo-workspace").length).toBeGreaterThan(0);
    });

    fireEvent.click(screen.getByRole("button", { name: "Open or create project" }));
    await waitFor(() => {
      expect(screen.getByRole("dialog")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Browse/i }));
    await waitFor(() => {
      expect(folderPicker).toHaveBeenCalledTimes(1);
      expect(inspectWorkspace).toHaveBeenCalledWith("D:\\projects\\new-coding-app");
    });

    fireEvent.click(screen.getByRole("button", { name: /Create & Open Project/i }));
    await waitFor(() => {
      expect(initWorkspace).toHaveBeenCalledWith({
        path: "D:\\projects\\new-coding-app",
        name: "new-coding-app",
        template: "coding",
        layout: "hidden",
        create_dir: true,
      });
    });
  });

  it("opens Agent & Model Studio and creates a new agent with a selected 9Router model", async () => {
    const { client, createAgent } = buildFakeClient();

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getAllByText("demo-workspace").length).toBeGreaterThan(0);
    });

    fireEvent.click(screen.getByRole("button", { name: "Add Agent" }));

    await waitFor(() => {
      expect(screen.getByRole("dialog")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText("Agent ID"), { target: { value: "coder" } });
    fireEvent.change(screen.getByLabelText("Display Name"), { target: { value: "Coder" } });
    fireEvent.change(screen.getByLabelText("Role"), { target: { value: "Implements changes" } });
    fireEvent.change(screen.getByLabelText("Agent model"), {
      target: { value: "cx/gpt-6-luna" },
    });
    fireEvent.change(screen.getByLabelText(/System Prompt/i), {
      target: { value: "Focus on minimal, tested diffs." },
    });

    fireEvent.click(screen.getByRole("button", { name: "Create Agent" }));
    await waitFor(() => {
      expect(createAgent).toHaveBeenCalledWith({
        id: "coder",
        name: "Coder",
        role: "Implements changes",
        model: "cx/gpt-6-luna",
        system_prompt: "Focus on minimal, tested diffs.",
      });
    });
  });

  it("renders tool_exec unified diff approval card and browses project files", async () => {
    const { client, respondApproval } = buildFakeClient();
    const diffApproval: ApprovalResponse = {
      id: "apr-tool-1",
      task_id: "task-root",
      agent_id: "strategist",
      action_kind: "tool_exec",
      summary: "Edit hello.py (1 replacement)",
      payload: {
        tool: "edit_file",
        category: "file_write",
        path: "hello.py",
        diff: "--- a/hello.py\n+++ b/hello.py\n@@ -1 +1 @@\n-VALUE = 1\n+VALUE = 42\n",
      },
      status: "pending",
      feedback: null,
      created_at: "2026-12-29T10:00:00Z",
      resolved_at: null,
    };
    (client.listPendingApprovals as ReturnType<typeof vi.fn>).mockResolvedValue([diffApproval]);

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("Approval Required · edit_file")).toBeInTheDocument();
    });
    expect(screen.getByText("+VALUE = 42")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => {
      expect(respondApproval).toHaveBeenCalledWith("apr-tool-1", { choice: "approve" });
    });

    // Browse project file inside Inspector Files tab.
    fireEvent.click(screen.getByRole("tab", { name: "Files" }));
    const inspector = screen.getByRole("complementary", { name: "Workspace inspector" });
    await waitFor(() => {
      expect(within(inspector).getByText("hello.py")).toBeInTheDocument();
    });
    fireEvent.click(within(inspector).getByText("hello.py"));
    await waitFor(() => {
      expect(within(inspector).getByText(/print\('hello noirch'\)/)).toBeInTheDocument();
    });
  });

  it("toggles sidebar and inspector panes and filters sidebar runs", async () => {
    const { client } = buildFakeClient();

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("kuliah-metopen")).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText("Filter runs and projects"), {
      target: { value: "nonexistent" },
    });
    expect(screen.getByText("No matching runs.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Toggle inspector" }));
    expect(screen.queryByRole("complementary", { name: "Workspace inspector" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Toggle sidebar" }));
    expect(screen.queryByRole("complementary", { name: "Projects and runs" })).not.toBeInTheDocument();
  });

  it("locks background scroll while WorkspaceModal is open and contains wheel events at boundaries", async () => {
    const { client } = buildFakeClient();

    const { container } = render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getAllByText("demo-workspace").length).toBeGreaterThan(0);
    });

    const appShell = container.querySelector(".app-shell");
    expect(appShell).not.toHaveClass("app-shell--modal-open");

    // ModelPicker dropdown wheel boundary containment.
    fireEvent.click(screen.getByLabelText("Task model override"));
    const popoverList = screen
      .getByRole("listbox", { name: "Task model override" })
      .querySelector(".model-popover-list") as HTMLElement;
    expect(popoverList).toBeTruthy();
    Object.defineProperty(popoverList, "scrollHeight", { value: 400, configurable: true });
    Object.defineProperty(popoverList, "clientHeight", { value: 200, configurable: true });
    Object.defineProperty(popoverList, "scrollTop", { value: 200, configurable: true });
    const modelWheelEvent = new WheelEvent("wheel", { deltaY: 120, bubbles: true, cancelable: true });
    popoverList.dispatchEvent(modelWheelEvent);
    expect(modelWheelEvent.defaultPrevented).toBe(true);
    fireEvent.keyDown(document, { key: "Escape" });

    // WorkspaceModal locks background shell and contains wheel events at bottom of recent-list.
    fireEvent.click(screen.getByRole("button", { name: "Open or create project" }));
    await waitFor(() => {
      expect(screen.getByRole("dialog")).toBeInTheDocument();
    });
    expect(appShell).toHaveClass("app-shell--modal-open");

    const recentList = document.querySelector(".recent-list") as HTMLElement;
    expect(recentList).toBeTruthy();
    Object.defineProperty(recentList, "scrollHeight", { value: 500, configurable: true });
    Object.defineProperty(recentList, "clientHeight", { value: 240, configurable: true });
    Object.defineProperty(recentList, "scrollTop", { value: 260, configurable: true });
    const recentWheelEvent = new WheelEvent("wheel", { deltaY: 100, bubbles: true, cancelable: true });
    recentList.dispatchEvent(recentWheelEvent);
    expect(recentWheelEvent.defaultPrevented).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Close projects dialog" }));
    await waitFor(() => {
      expect(appShell).not.toHaveClass("app-shell--modal-open");
    });
  });

  it("renders the 3-piece diagonal-cut Noirch mark and custom frameless window controls", async () => {
    const { client } = buildFakeClient();
    const minimize = vi.fn();
    const toggleMaximize = vi.fn();
    const close = vi.fn();

    const { container } = render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
        showWindowControls
        windowActions={{ minimize, toggleMaximize, close }}
      />,
    );

    await waitFor(() => {
      expect(screen.getAllByText("demo-workspace").length).toBeGreaterThan(0);
    });

    const mark = container.querySelector(".noirch-mark-svg");
    expect(mark).toBeTruthy();
    expect(mark?.querySelectorAll("path").length).toBe(3);

    fireEvent.click(screen.getByRole("button", { name: "Minimize window" }));
    fireEvent.click(screen.getByRole("button", { name: "Maximize window" }));
    fireEvent.click(screen.getByRole("button", { name: "Close window" }));

    expect(minimize).toHaveBeenCalledTimes(1);
    expect(toggleMaximize).toHaveBeenCalledTimes(1);
    expect(close).toHaveBeenCalledTimes(1);
  });

  it("starts a new channel after clicking New Run and supports inline channel delete", async () => {
    const { client, createTask, deleteChannel } = buildFakeClient();

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getAllByText("Launch checklist draft").length).toBeGreaterThan(0);
    });

    // Follow-up placeholder appears while viewing an existing channel.
    expect(screen.getByPlaceholderText(/Reply in this thread/i)).toBeInTheDocument();

    // Clicking New Run clears selected channel so next send creates a new channel (null).
    fireEvent.click(screen.getByRole("button", { name: "New Run" }));
    expect(screen.getByPlaceholderText(/Start a new run/i)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Task request"), {
      target: { value: "Brand new topic" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => {
      expect(createTask).toHaveBeenCalledWith(
        "Brand new topic",
        null,
        null,
        { active_rules: ["builtin:natural-team", "builtin:token-saver"], active_skills: [] },
      );
    });

    // Inline delete confirmation without native alert/confirm popup.
    fireEvent.click(screen.getByRole("button", { name: "Delete Launch checklist draft" }));
    fireEvent.click(
      screen.getByRole("button", { name: "Confirm delete Launch checklist draft" }),
    );
    await waitFor(() => {
      expect(deleteChannel).toHaveBeenCalledWith("ch-alpha");
    });
  });

  it("switches to No Project scratchpad from sidebar and shows its artifacts folder", async () => {
    const { client, openScratchWorkspace } = buildFakeClient();

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getAllByText("demo-workspace").length).toBeGreaterThan(0);
    });

    fireEvent.click(screen.getByRole("button", { name: "New No Project run" }));

    await waitFor(() => {
      expect(openScratchWorkspace).toHaveBeenCalledTimes(1);
    });

    await waitFor(() => {
      expect(screen.getByText(/Switched to No Project/i)).toBeInTheDocument();
    });
  });

  it("renders No Project scratchpad with outputs_dir caption and without Git UI", async () => {
    const { client } = buildFakeClient(WORKSPACE_SCRATCH);

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getAllByText("No Project").length).toBeGreaterThan(0);
    });

    expect(screen.queryByRole("tab", { name: "Git" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Artifacts" }));
    await waitFor(() => {
      expect(
        screen.getByText("C:\\Users\\User\\AppData\\Local\\noirch\\scratch\\outputs"),
      ).toBeInTheDocument();
    });
  });

  it("renders MODEL [Role] nicknames, formatted markdown, copy button, and minimap navigator", async () => {
    const { client } = buildFakeClient();
    const mdContent = "## Key Takeaways\n\n- **Bold point** with `inline_code`\n- Second item";
    (client.getTranscript as ReturnType<typeof vi.fn>).mockResolvedValue([
      MESSAGES[0],
      {
        ...MESSAGES[1],
        content: mdContent,
      },
      MESSAGES[2],
    ]);

    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });

    const { container } = render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("Gemini 4 Neon High")).toBeInTheDocument();
    });

    expect(screen.getByText("[Strategist]")).toBeInTheDocument();
    expect(screen.getByText("Claude Sonnet 5.5")).toBeInTheDocument();
    expect(screen.getByText("[Critic]")).toBeInTheDocument();
    expect(screen.queryByText("[Teammate Strategist]")).not.toBeInTheDocument();

    // Markdown rendered into real HTML elements, not raw "##" or "**".
    expect(screen.getByRole("heading", { level: 2, name: "Key Takeaways" })).toBeInTheDocument();
    expect(container.querySelector(".markdown-body strong")?.textContent).toBe("Bold point");
    expect(container.querySelector(".md-inline-code")?.textContent).toBe("inline_code");

    // Copy button below agent reply copies raw markdown and shows Copied.
    fireEvent.click(
      screen.getByRole("button", {
        name: "Copy reply from Gemini 4 Neon High [Strategist]",
      }),
    );
    await waitFor(() => {
      expect(writeText).toHaveBeenCalledWith(mdContent);
      expect(screen.getByText("Copied")).toBeInTheDocument();
    });

    // Floating minimap renders buttons for human + agent turns.
    const minimap = screen.getByRole("navigation", { name: "Message navigator" });
    expect(within(minimap).getAllByRole("button")).toHaveLength(3);
  });

  it("shows live typing/thinking and tool execution status for running tasks", async () => {
    const { client } = buildFakeClient();
    (client.listPendingApprovals as ReturnType<typeof vi.fn>).mockResolvedValue([]);
    (client.listTasks as ReturnType<typeof vi.fn>).mockResolvedValue([
      { ...TASKS[0], status: "running" },
    ]);
    (client.listChannelEvents as ReturnType<typeof vi.fn>).mockResolvedValue([
      {
        seq: 1,
        event_id: "ev-1",
        type: "tool_call_requested",
        channel_id: "ch-alpha",
        task_id: "task-root",
        timestamp: "2026-12-30T12:00:00Z",
        payload: { tool: "read_file", args: { path: "hello.py" } },
      },
    ]);

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("Reading hello.py…")).toBeInTheDocument();
    });
  });

  it("auto-fills Agent ID, Name, Role, and System Prompt when applying a role preset in Studio", async () => {
    const { client } = buildFakeClient();

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getAllByText("demo-workspace").length).toBeGreaterThan(0);
    });

    fireEvent.click(screen.getByRole("button", { name: "Add Agent" }));
    await waitFor(() => {
      expect(screen.getByLabelText("Role template")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Scriptwriter" }));

    expect(screen.getByLabelText("Temperature")).toBeInTheDocument();
    expect((screen.getByLabelText("Agent ID") as HTMLInputElement).value).toBe("scriptwriter");
    expect((screen.getByLabelText("Display Name") as HTMLInputElement).value).toBe("Scriptwriter");
    expect((screen.getByLabelText("Role") as HTMLInputElement).value).toContain("short-form scripts");
    expect((screen.getByLabelText(/System Prompt/i) as HTMLTextAreaElement).value).toContain(
      "You are the Scriptwriter.",
    );
  });

  it("renders ask_human question card, per-model Usage tab, and Composer Rules & Skills picker", async () => {
    const { client, respondApproval, createTask } = buildFakeClient();
    const questionApproval: ApprovalResponse = {
      id: "apr-q-1",
      task_id: "task-root",
      agent_id: "strategist",
      action_kind: "ask_human",
      summary: "Prefer dark editorial or bright playful visual tone?",
      payload: { question: "Prefer dark editorial or bright playful visual tone?" },
      status: "pending",
      feedback: null,
      created_at: "2026-12-31T01:00:00Z",
      resolved_at: null,
    };
    (client.listPendingApprovals as ReturnType<typeof vi.fn>).mockResolvedValue([questionApproval]);

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("Question for You")).toBeInTheDocument();
    });

    // Answer ask_human question using wrapping textarea (Ctrl+Enter newline, Enter send).
    const answerBox = screen.getByLabelText("Answer for agent") as HTMLTextAreaElement;
    expect(answerBox.tagName).toBe("TEXTAREA");
    fireEvent.change(answerBox, { target: { value: "Dark editorial" } });
    fireEvent.keyDown(answerBox, { key: "Enter", ctrlKey: true });
    expect(answerBox.value).toBe("Dark editorial\n");
    expect(respondApproval).not.toHaveBeenCalled();

    fireEvent.change(answerBox, { target: { value: "Dark editorial" } });
    fireEvent.keyDown(answerBox, { key: "Enter" });
    await waitFor(() => {
      expect(respondApproval).toHaveBeenCalledWith("apr-q-1", {
        choice: "approve",
        feedback: "Dark editorial",
      });
    });

    // Token Usage tab shows per-model breakdown.
    fireEvent.click(screen.getByRole("tab", { name: "Usage" }));
    await waitFor(() => {
      expect(screen.getByText("5.1k")).toBeInTheDocument();
      expect(screen.getByText("3.4k tok")).toBeInTheDocument();
      expect(screen.getByText("1.7k tok")).toBeInTheDocument();
    });

    // Composer textarea has spellCheck disabled & Rules/Skills picker passes selection to createTask.
    const textarea = screen.getByLabelText("Task request");
    expect(textarea).toHaveAttribute("spellcheck", "false");

    fireEvent.click(screen.getByRole("button", { name: "Select rules and skills" }));
    await waitFor(() => {
      expect(screen.getByRole("dialog", { name: "Rules and skills selector" })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: "Remotion" }));
    fireEvent.change(textarea, { target: { value: "Buat video Remotion" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => {
      expect(createTask).toHaveBeenCalledWith(
        "Buat video Remotion",
        null,
        "ch-alpha",
        {
          active_rules: ["builtin:natural-team", "no-ai-slop"],
          active_skills: ["remotion-best-practices"],
        },
      );
    });
  });

  it("sends prompt on Enter (not Shift+Enter) and allows nested touchpad scroll in Studio Rules & Skills", async () => {
    const { client, createTask } = buildFakeClient();

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getAllByText("demo-workspace").length).toBeGreaterThan(0);
    });

    const textarea = screen.getByLabelText("Task request") as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "Hello line 1" } });
    fireEvent.keyDown(textarea, { key: "Enter", shiftKey: true });
    expect(createTask).not.toHaveBeenCalled();

    fireEvent.keyDown(textarea, { key: "Enter", ctrlKey: true });
    expect(textarea.value).toBe("Hello line 1\n");
    expect(createTask).not.toHaveBeenCalled();

    fireEvent.keyDown(textarea, { key: "Enter" });
    await waitFor(() => {
      expect(createTask).toHaveBeenCalledTimes(1);
    });

    // Open Studio -> Rules & Skills tab and verify nested list wheel events are NOT blocked.
    fireEvent.click(screen.getByRole("button", { name: "Open Agent Studio" }));
    await waitFor(() => {
      expect(screen.getByRole("tab", { name: "Rules & Skills" })).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("tab", { name: "Rules & Skills" }));

    const modalPanel = document.querySelector(".studio-modal") as HTMLElement;
    const innerList = document.querySelector(".studio-library-scroll") as HTMLElement;
    expect(modalPanel).toBeTruthy();
    expect(innerList).toBeTruthy();
    Object.defineProperty(modalPanel, "scrollHeight", { value: 500, configurable: true });
    Object.defineProperty(modalPanel, "clientHeight", { value: 500, configurable: true });
    Object.defineProperty(innerList, "scrollHeight", { value: 600, configurable: true });
    Object.defineProperty(innerList, "clientHeight", { value: 240, configurable: true });
    Object.defineProperty(innerList, "scrollTop", { value: 0, configurable: true });

    const wheelDown = new WheelEvent("wheel", { deltaY: 100, bubbles: true, cancelable: true });
    innerList.dispatchEvent(wheelDown);
    expect(wheelDown.defaultPrevented).toBe(false);
  });

  it("replaces Send with Stop while a task is running without approval and cancels on click", async () => {
    const { client, cancelTask } = buildFakeClient();
    (client.listPendingApprovals as ReturnType<typeof vi.fn>).mockResolvedValue([]);
    (client.listTasks as ReturnType<typeof vi.fn>).mockResolvedValue([
      { ...TASKS[0], status: "running" },
    ]);

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    const stopBtn = await screen.findByRole("button", { name: "Stop running agent" });
    expect(screen.queryByRole("button", { name: "Send" })).not.toBeInTheDocument();

    fireEvent.click(stopBtn);
    await waitFor(() => {
      expect(cancelTask).toHaveBeenCalledWith("task-root");
    });
  });

  it("keeps Send button when a running task is waiting on a pending approval", async () => {
    const { client } = buildFakeClient();
    (client.listTasks as ReturnType<typeof vi.fn>).mockResolvedValue([
      { ...TASKS[0], status: "running" },
    ]);

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Send" })).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: "Stop running agent" })).not.toBeInTheDocument();
  });

  it("renders markdown inside finalize approval card instead of raw markdown tokens", async () => {
    const { client } = buildFakeClient();
    const mdApproval: ApprovalResponse = {
      ...APPROVALS[0],
      action_kind: "finalize",
      summary: "## Ringkasan Final\n\n- **Jalur utama**: Remotion\n- *Risiko*: IP karakter",
    };
    (client.listPendingApprovals as ReturnType<typeof vi.fn>).mockResolvedValue([mdApproval]);

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    const heading = await screen.findByRole("heading", { level: 2, name: "Ringkasan Final" });
    expect(heading).toBeInTheDocument();
    expect(heading.closest(".approval-summary-markdown")?.querySelector("strong")?.textContent).toBe(
      "Jalur utama",
    );
    expect(screen.getByLabelText("Rejection feedback").tagName).toBe("TEXTAREA");
  });

  it("shows floating Reply popover on selected agent text and quotes into Composer or ApprovalCard", async () => {
    const { client, createTask, respondApproval } = buildFakeClient();
    (client.listPendingApprovals as ReturnType<typeof vi.fn>).mockResolvedValue([]);

    const { container } = render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getAllByText("Launch checklist draft").length).toBeGreaterThan(0);
    });

    const criticContent = container.querySelector(
      '.turn-agent-content[data-quote-author="critic"]',
    ) as HTMLElement;
    expect(criticContent).toBeTruthy();

    const range = document.createRange();
    range.selectNodeContents(criticContent);
    const sel = window.getSelection();
    sel?.removeAllRanges();
    sel?.addRange(range);

    fireEvent.mouseUp(criticContent);
    const replyBtn = await screen.findByRole("button", { name: "Reply" });
    fireEvent.click(replyBtn);

    await waitFor(() => {
      expect(screen.getByRole("note", { name: "Quoted reply preview" })).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText("Task request"), {
      target: { value: "Bahas poin ini lebih detail" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => {
      expect(createTask).toHaveBeenCalledWith(
        expect.stringContaining("@critic\n\n> [@critic]:\n>"),
        null,
        "ch-alpha",
        { active_rules: ["builtin:natural-team", "builtin:token-saver"], active_skills: [] },
      );
    });

    // Now test quoting while an approval card is pending -> routes into ApprovalCard feedback.
    (client.listPendingApprovals as ReturnType<typeof vi.fn>).mockResolvedValue(APPROVALS);
    fireEvent.click(screen.getByTitle("Launch checklist draft · @strategist"));
    await waitFor(() => {
      expect(screen.getByLabelText("Rejection feedback")).toBeInTheDocument();
    });

    const criticAgain = container.querySelector(
      '.turn-agent-content[data-quote-author="critic"]',
    ) as HTMLElement;
    const range2 = document.createRange();
    range2.selectNodeContents(criticAgain);
    const sel2 = window.getSelection();
    sel2?.removeAllRanges();
    sel2?.addRange(range2);
    fireEvent.mouseUp(criticAgain);

    const replyBtn2 = await screen.findByRole("button", { name: "Reply" });
    fireEvent.click(replyBtn2);

    fireEvent.change(screen.getByLabelText("Rejection feedback"), {
      target: { value: "Revisi bagian ini" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));

    await waitFor(() => {
      expect(respondApproval).toHaveBeenCalledWith("apr-1", {
        choice: "reject",
        feedback: expect.stringContaining("> [@critic]:\n>"),
      });
    });
  });

  it("uploads attached image from Composer, submits attachment path, and opens lightbox preview", async () => {
    const { client, createTask, uploadImage } = buildFakeClient();
    (client.getTranscript as ReturnType<typeof vi.fn>).mockResolvedValue([
      {
        ...MESSAGES[0],
        content: "Cek layout frame\n\n[Image: .noirch/attachments/img-abc123.png]",
      },
      {
        id: "msg-tool-img",
        channel_id: "ch-alpha",
        task_id: "task-root",
        author_kind: "system",
        author_id: "system",
        author_label: "[System]",
        content:
          "[Tool: view_image · OK] Inspected image out/frame-03s.png (1080x1920, image/png)\nImage attached",
        created_at: "2026-12-28T08:01:00Z",
      },
    ]);

    render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("Cek layout frame")).toBeInTheDocument();
    });

    // Both human attachment thumbnail and view_image tool preview render and open lightbox.
    const humanThumbBtn = screen.getByRole("button", {
      name: "Preview .noirch/attachments/img-abc123.png",
    });
    expect(
      screen.getByRole("button", { name: "Preview out/frame-03s.png" }),
    ).toBeInTheDocument();
    fireEvent.click(humanThumbBtn);
    expect(screen.getByRole("dialog", { name: "Image preview" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close image preview" }));
    expect(screen.queryByRole("dialog", { name: "Image preview" })).not.toBeInTheDocument();

    // Upload image via hidden file input and send with empty text.
    const fileInput = screen.getByLabelText("Upload image file") as HTMLInputElement;
    const file = new File([new Uint8Array([137, 80, 78, 71])], "frame.png", {
      type: "image/png",
    });
    fireEvent.change(fileInput, { target: { files: [file] } });

    await waitFor(() => {
      expect(uploadImage).toHaveBeenCalledTimes(1);
      expect(screen.getByLabelText("Attached images")).toBeInTheDocument();
    });
    expect(screen.getByText("frame.png")).toBeInTheDocument();
    expect(screen.getByText("1080×1920")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => {
      expect(createTask).toHaveBeenCalledWith("", null, "ch-alpha", {
        active_rules: ["builtin:natural-team", "builtin:token-saver"],
        active_skills: [],
        attachments: [".noirch/attachments/img-abc123.png"],
      });
    });
  });

  it("supports drag-and-drop onto center pane and global window paste for Win+V screenshots", async () => {
    const { client, uploadImage } = buildFakeClient();

    const { container } = render(
      <App
        initialConnection={{
          baseUrl: "http://127.0.0.1:8765",
          token: "test-token",
          source: "env",
        }}
        clientFactory={() => client}
        disableWebSocket
      />,
    );

    await waitFor(() => {
      expect(screen.getAllByText("demo-workspace").length).toBeGreaterThan(0);
    });

    const centerPane = container.querySelector(".center-pane") as HTMLElement;
    const dropped = new File([new Uint8Array([137, 80, 78, 71])], "dragged.png", {
      type: "image/png",
    });

    fireEvent.dragEnter(centerPane, {
      dataTransfer: { types: ["Files"], files: [dropped], items: [] },
    });
    expect(screen.getByText("Drop image(s) to attach")).toBeInTheDocument();

    fireEvent.drop(centerPane, {
      dataTransfer: { types: ["Files"], files: [dropped], items: [] },
    });

    await waitFor(() => {
      expect(uploadImage).toHaveBeenCalledTimes(1);
      expect(screen.getByLabelText("Attached images")).toBeInTheDocument();
    });

    // Global window paste works even when textarea is not focused (e.g. Win+V clipboard history).
    const pasted = new File([new Uint8Array([137, 80, 78, 71])], "winv.png", {
      type: "image/png",
    });
    const pasteEvent = new Event("paste", { bubbles: true, cancelable: true });
    Object.defineProperty(pasteEvent, "clipboardData", {
      value: {
        files: [pasted],
        items: [{ kind: "file", getAsFile: () => pasted }],
      },
    });
    window.dispatchEvent(pasteEvent);

    await waitFor(() => {
      expect(uploadImage).toHaveBeenCalledTimes(2);
    });
  });
});
