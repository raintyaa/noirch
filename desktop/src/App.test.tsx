import { fireEvent, render, screen, waitFor } from "@testing-library/react";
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

const WORKSPACE: WorkspaceResponse = {
  name: "demo-workspace",
  root_dir: "D:\\demo",
  lead_agent_id: "strategist",
  approval_on: ["finalize"],
  max_turns_per_task: 8,
  max_hops_per_request: 6,
  packet_char_budget: 12000,
  turn_timeout_seconds: 120,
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

function buildFakeClient() {
  const createTask = vi.fn().mockResolvedValue({
    channel_id: "ch-alpha",
    root_task_id: "task-new",
    status: "queued",
  });
  const respondApproval = vi.fn().mockResolvedValue({
    approval_id: "apr-1",
    accepted: true,
  });
  const listArtifacts = vi.fn().mockResolvedValue([
    { name: "checklist.md", size_bytes: 54 },
  ]);
  const readArtifact = vi.fn().mockResolvedValue({
    name: "checklist.md",
    content: "# Saved Launch Checklist\n- Shipped",
  });

  const client = {
    getHealth: vi.fn().mockResolvedValue({
      status: "ok",
      version: "0.1.0",
      workspace: "demo-workspace",
    }),
    getWorkspace: vi.fn().mockResolvedValue(WORKSPACE),
    checkModels: vi.fn().mockResolvedValue({ ok: true, missing_models: [], error: null }),
    listChannels: vi.fn().mockResolvedValue(CHANNELS),
    getTranscript: vi.fn().mockResolvedValue(MESSAGES),
    listTasks: vi.fn().mockResolvedValue(TASKS),
    createTask,
    resumeTask: vi.fn().mockResolvedValue({
      channel_id: "ch-alpha",
      root_task_id: "task-root",
      task_id: "task-root",
      status: "running",
    }),
    cancelTask: vi.fn().mockResolvedValue({ cancelled_task_ids: ["task-root"] }),
    listPendingApprovals: vi.fn().mockResolvedValue(APPROVALS),
    respondApproval,
    listArtifacts,
    readArtifact,
  } as unknown as NoirchClient;

  return { client, createTask, respondApproval, readArtifact };
}

describe("App workbench", () => {
  it("loads workspace, renders transcript and handles approval preview, reject, approve, composer, and artifact viewer", async () => {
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
      expect(screen.getByText("demo-workspace")).toBeInTheDocument();
    });
    expect(screen.getByText("[Human]")).toBeInTheDocument();
    expect(screen.getByText("[Teammate Strategist]")).toBeInTheDocument();
    expect(screen.getByText("Approval Gate · Finalize Output")).toBeInTheDocument();

    // Expand proposed artifact preview inside the inline approval card before approving.
    fireEvent.click(screen.getByRole("button", { name: /checklist\.md/i }));
    expect(screen.getByText(/# Launch Checklist/)).toBeInTheDocument();

    // Reject with feedback flow.
    fireEvent.click(screen.getByRole("button", { name: "Reject with Feedback" }));
    fireEvent.change(screen.getByLabelText("Rejection feedback"), {
      target: { value: "Add rollback step." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit Rejection" }));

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

    // Composer @mention chip + submit.
    fireEvent.click(screen.getByRole("button", { name: "@strategist" }));
    const textarea = screen.getByLabelText("Task request");
    fireEvent.change(textarea, {
      target: { value: "@strategist Prepare release notes" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => {
      expect(createTask).toHaveBeenCalledWith("@strategist Prepare release notes");
    });

    // Artifacts tab preview.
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
});
