import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, api, setAuthToken, setUnauthorizedHandler } from "./client";

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  setAuthToken(null);
  setUnauthorizedHandler(null);
});

describe("client unauthorized handling", () => {  it("notifies the registered handler when any request returns 401", async () => {
    const handled: string[] = [];
    setAuthToken("expired-token");
    setUnauthorizedHandler(() => handled.push("401"));
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({ error: { code: "UNAUTHORIZED", message: "token expired" } }, 401),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(api.getRun("run_1")).rejects.toBeInstanceOf(ApiError);

    expect(handled).toEqual(["401"]);
    const headers = new Headers((fetchMock.mock.calls[0][1] as RequestInit).headers);
    expect(headers.get("Authorization")).toBe("Bearer expired-token");
  });

  it("does not notify for a rejected login, so the form does not loop to /login", async () => {
    const handled: string[] = [];
    setUnauthorizedHandler(() => handled.push("401"));
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValue(
          jsonResponse({ error: { code: "INVALID_CREDENTIALS", message: "bad credentials" } }, 401),
        ),
    );

    await expect(api.login("analyst@acme.test", "wrong-password")).rejects.toBeInstanceOf(ApiError);

    expect(handled).toEqual([]);
  });

  it("does not notify on success", async () => {
    const handled: string[] = [];
    setUnauthorizedHandler(() => handled.push("401"));
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse({ events: [] }, 200),
      ),
    );

    await api.getEvents("run_1");

    expect(handled).toEqual([]);
  });

  it("passes the composite run-list cursor to the API", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({ runs: [], next_before_created_at: null, next_before_id: null }, 200),
    );
    vi.stubGlobal("fetch", fetchMock);

    await api.listRuns({
      limit: 8,
      beforeCreatedAt: "2026-11-26T00:59:00Z",
      beforeId: "run_oldest",
    });

    const url = String(fetchMock.mock.calls[0][0]);
    expect(url).toContain("/analyses?limit=8");
    expect(url).toContain("before_created_at=2026-11-26T00%3A59%3A00Z");
    expect(url).toContain("before_id=run_oldest");
  });
});
