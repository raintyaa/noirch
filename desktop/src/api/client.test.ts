import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, NoirchClient } from "./client";

describe("NoirchClient", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("normalizes trailing slash and sends bearer token header", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify({ status: "ok", version: "0.1.0", workspace: "demo" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const client = new NoirchClient("http://127.0.0.1:8765///", "secret-token-123");
    const health = await client.getHealth();

    expect(health.workspace).toBe("demo");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:8765/api/health");
    expect((init.headers as Record<string, string>).Authorization).toBe(
      "Bearer secret-token-123",
    );
  });

  it("posts JSON payload to /api/tasks", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({ channel_id: "ch-1", root_task_id: "task-1", status: "queued" }),
        { status: 201, headers: { "Content-Type": "application/json" } },
      ),
    );

    const client = new NoirchClient("http://127.0.0.1:8765", "tok");
    const created = await client.createTask("@strategist Write launch plan");

    expect(created.channel_id).toBe("ch-1");
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:8765/api/tasks");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({
      request: "@strategist Write launch plan",
    });
  });

  it("throws ApiError with status and detail for 401 and 409 responses", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Invalid or missing bearer token." }), {
          status: 401,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Approval already resolved." }), {
          status: 409,
          headers: { "Content-Type": "application/json" },
        }),
      );

    const client = new NoirchClient("http://127.0.0.1:8765", "bad-tok");

    await expect(client.getHealth()).rejects.toMatchObject({
      name: "ApiError",
      status: 401,
      detail: "Invalid or missing bearer token.",
    } satisfies Partial<ApiError>);

    await expect(
      client.respondApproval("apr-1", { choice: "approve" }),
    ).rejects.toMatchObject({
      name: "ApiError",
      status: 409,
      detail: "Approval already resolved.",
    } satisfies Partial<ApiError>);
  });

  it("posts workspace open and init payloads", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ name: "my-app", root_dir: "D:\\my-app", agents: [] }), {
          status: 201,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ name: "other-app", root_dir: "D:\\other", agents: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );

    const client = new NoirchClient("http://127.0.0.1:8765", "tok");
    await client.initWorkspace({
      path: "D:\\my-app",
      name: "my-app",
      template: "coding",
      layout: "hidden",
      create_dir: true,
    });
    await client.openWorkspace("D:\\other");

    const [initUrl, initOpts] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(initUrl).toBe("http://127.0.0.1:8765/api/workspaces/init");
    expect(JSON.parse(String(initOpts.body))).toEqual({
      path: "D:\\my-app",
      name: "my-app",
      template: "coding",
      layout: "hidden",
      create_dir: true,
    });

    const [openUrl, openOpts] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(openUrl).toBe("http://127.0.0.1:8765/api/workspaces/open");
    expect(JSON.parse(String(openOpts.body))).toEqual({ path: "D:\\other" });
  });

  it("posts to /api/workspaces/scratch for No Project scratchpad", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          name: "No Project",
          root_dir: "C:\\Users\\User\\AppData\\Local\\noirch\\scratch",
          outputs_dir: "C:\\Users\\User\\AppData\\Local\\noirch\\scratch\\outputs",
          is_scratch: true,
          agents: [],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    const client = new NoirchClient("http://127.0.0.1:8765", "tok");
    const ws = await client.openScratchWorkspace();

    expect(ws.is_scratch).toBe(true);
    expect(ws.outputs_dir).toBe("C:\\Users\\User\\AppData\\Local\\noirch\\scratch\\outputs");
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:8765/api/workspaces/scratch");
    expect(init.method).toBe("POST");
  });

  it("handles listModels, model_override, agent CRUD, and settings update", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ models: ["cx/gpt-6-luna"], error: null }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ channel_id: "ch-2", root_task_id: "t-2", status: "queued" }),
          { status: 201, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ name: "demo", agents: [] }), {
          status: 201,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ name: "demo", agents: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ name: "demo", agents: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ name: "renamed", agents: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );

    const client = new NoirchClient("http://127.0.0.1:8765", "tok");
    const catalog = await client.listModels();
    expect(catalog.models).toEqual(["cx/gpt-6-luna"]);

    await client.createTask("Hello", "cx/gpt-6-luna");
    await client.createAgent({
      id: "coder",
      name: "Coder",
      role: "Writes code",
      model: "cx/gpt-6-luna",
      system_prompt: "Code cleanly.",
    });
    await client.updateAgent("coder", { model: "ag/claude-sonnet-5-5" });
    await client.deleteAgent("coder");
    await client.updateWorkspaceSettings({ name: "renamed", max_turns_per_task: 12 });

    expect(JSON.parse(String((fetchMock.mock.calls[1] as [string, RequestInit])[1].body))).toEqual({
      request: "Hello",
      model_override: "cx/gpt-6-luna",
    });
    expect((fetchMock.mock.calls[3] as [string, RequestInit])[1].method).toBe("PUT");
    expect((fetchMock.mock.calls[4] as [string, RequestInit])[1].method).toBe("DELETE");
    expect((fetchMock.mock.calls[5] as [string, RequestInit])[1].method).toBe("PUT");
  });

  it("fetches project files, file content, git status, and channel events", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ path: "src", entries: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ path: "src/app.py", content: "x = 1", truncated: false }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ ok: true, status: "## main", diff: null }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify([]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      );

    const client = new NoirchClient("http://127.0.0.1:8765", "tok");
    expect((await client.listProjectFiles("src")).path).toBe("src");
    expect((await client.readProjectFile("src/app.py")).content).toBe("x = 1");
    expect((await client.getGitStatus()).status).toBe("## main");
    expect(await client.listChannelEvents("ch-1")).toEqual([]);
    expect((fetchMock.mock.calls[0] as [string, RequestInit])[0]).toContain(
      "/api/workspace/files?path=src",
    );
    expect((fetchMock.mock.calls[3] as [string, RequestInit])[0]).toContain(
      "/api/channels/ch-1/events",
    );
  });

  it("fetches built-in role presets from /api/workspace/role-presets", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify([
          {
            id: "scriptwriter",
            name: "Scriptwriter",
            category: "Design & Content",
            role: "Writes short-form scripts",
            summary: "Crafts hooks and beats",
            system_prompt: "You are a Scriptwriter.",
          },
        ]),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    const client = new NoirchClient("http://127.0.0.1:8765", "tok");
    const presets = await client.listRolePresets();

    expect(presets).toHaveLength(1);
    expect(presets[0]?.id).toBe("scriptwriter");
    const [url] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:8765/api/workspace/role-presets");
  });

  it("fetches workspace library, syncs library, and reads channel usage", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            library_root: "C:\\noirch\\library",
            active_rules: ["builtin:natural-team"],
            active_skills: [],
            rules: [],
            skills: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ rules_synced: 4, skills_synced: 30, library_root: "C:\\noirch\\library" }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            channel_id: "ch-1",
            total_turns: 2,
            prompt_tokens: 1000,
            completion_tokens: 200,
            total_tokens: 1200,
            has_estimated: false,
            last_context_chars: 4000,
            packet_char_budget: 60000,
            models: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );

    const client = new NoirchClient("http://127.0.0.1:8765", "tok");
    expect((await client.getWorkspaceLibrary()).active_rules).toEqual(["builtin:natural-team"]);
    expect((await client.syncWorkspaceLibrary()).skills_synced).toBe(30);
    expect((await client.getChannelUsage("ch-1")).total_tokens).toBe(1200);
    expect((fetchMock.mock.calls[1] as [string, RequestInit])[1].method).toBe("POST");
    expect((fetchMock.mock.calls[2] as [string, RequestInit])[0]).toContain("/api/channels/ch-1/usage");
  });
});
