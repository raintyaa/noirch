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
});
