import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, api, setTokenProvider, setUnauthorizedHandler } from "./client";

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  setTokenProvider(() => null);
  setUnauthorizedHandler(null);
});

describe("client unauthorized handling", () => {
  it("notifies the registered handler when any request returns 401", async () => {
    const handled: string[] = [];
    setTokenProvider(() => "expired-token");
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
});
