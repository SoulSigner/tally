import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useEffect } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "../api/client";
import LoginPage from "../pages/LoginPage";
import { AuthProvider, useAuth } from "./AuthProvider";

const LOGIN_PAYLOAD = {
  access_token: "tok-1",
  token_type: "bearer",
  expires_in: 1800,
  user: {
    id: "u-1",
    email: "analyst@acme.test",
    role: "analyst",
    tenant_id: "acme-retail",
    scopes: ["analysis:read"],
  },
  tenant: { id: "acme-retail" },
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function Probe() {
  const { token, notice, login } = useAuth();
  return (
    <div>
      <output data-testid="token">{token ?? "none"}</output>
      <output data-testid="notice">{notice ?? ""}</output>
      <button
        type="button"
        onClick={() => {
          void login("analyst@acme.test", "tally-demo-2026").catch(() => undefined);
        }}
      >
        sign-in
      </button>
      <button type="button" onClick={() => void api.getRun("run_1").catch(() => undefined)}>
        fetch-run
      </button>
    </div>
  );
}

function renderHarness() {
  return render(
    <MemoryRouter>
      <AuthProvider>
        <Probe />
        <LoginPage />
      </AuthProvider>
    </MemoryRouter>,
  );
}

/**
 * Reproduces the mount-order hazard: a child effect fires right after login,
 * before the provider's own effects have run.
 */
function ImmediateFetch() {
  const { token } = useAuth();
  useEffect(() => {
    if (token) {
      void api.listRuns().catch(() => undefined);
    }
  }, [token]);
  return null;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("AuthProvider unauthorized handling", () => {
  it("clears the token and shows the expiry notice when a request returns 401", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/auth/login")) {
          return jsonResponse(LOGIN_PAYLOAD);
        }
        return jsonResponse({ error: { code: "UNAUTHORIZED", message: "token expired" } }, 401);
      }),
    );
    renderHarness();

    fireEvent.click(screen.getByRole("button", { name: "sign-in" }));
    await waitFor(() => expect(screen.getByTestId("token")).toHaveTextContent("tok-1"));

    fireEvent.click(screen.getByRole("button", { name: "fetch-run" }));

    await waitFor(() => expect(screen.getByTestId("token")).toHaveTextContent("none"));
    expect(screen.getByTestId("notice")).toHaveTextContent("登录已过期，请重新登录");
    expect(screen.getByRole("alert")).toHaveTextContent("登录已过期，请重新登录");
  });

  it("does not flag an expired session when login itself fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse({ error: { code: "INVALID_CREDENTIALS", message: "bad credentials" } }, 401),
      ),
    );
    renderHarness();

    fireEvent.click(screen.getByRole("button", { name: "sign-in" }));

    await waitFor(() => expect(screen.getByTestId("token")).toHaveTextContent("none"));
    expect(screen.getByTestId("notice")).toHaveTextContent("");
  });

  it("sends the token on a request fired immediately after login", async () => {
    const authHeaders: (string | null)[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const headers = new Headers(init?.headers);
        if (url.endsWith("/auth/login")) {
          return jsonResponse(LOGIN_PAYLOAD);
        }
        authHeaders.push(headers.get("Authorization"));
        return jsonResponse({ runs: [], next_before_created_at: null, next_before_id: null });
      }),
    );
    render(
      <MemoryRouter>
        <AuthProvider>
          <Probe />
          <ImmediateFetch />
        </AuthProvider>
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole("button", { name: "sign-in" }));

    await waitFor(() => expect(authHeaders).toContain("Bearer tok-1"));
  });
});
