import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { AuthProvider } from "./auth/AuthProvider";

const LOGIN_PAYLOAD = {
  access_token: "tok-1",
  token_type: "bearer",
  expires_in: 1800,
  user: {
    id: "u-1",
    email: "analyst@acme.test",
    role: "analyst",
    tenant_id: "acme-retail",
    scopes: ["analysis:read", "analysis:write"],
  },
  tenant: { id: "acme-retail" },
};

const RUN_DETAIL = {
  run: {
    id: "run_7",
    status: "COMPLETED",
    current_stage: "COMPLETED",
    last_completed_stage: "report",
    question: "深链恢复的对账",
    period: "2026-10",
    locale: "zh-CN",
    attempt: 1,
    snapshot_id: "snap-7",
    rule_version: "v1.3",
    data_version: "seed-1",
    error_code: null,
    error_message: null,
    parent_run_id: null,
    is_demo: false,
    created_at: "2026-11-26T01:00:00Z",
    updated_at: "2026-11-26T01:01:00Z",
  },
  events: [],
  claims: [],
  kpis: null,
  bridge: null,
  verification: null,
  report_url: null,
  drilldown: null,
  links: { self: "/api/v1/analyses/run_7", events: "/api/v1/analyses/run_7/events" },
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{`${location.pathname}${location.search}`}</output>;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("deep link restoration", () => {
  it("keeps the requested run across the login redirect", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/auth/login")) {
          return jsonResponse(LOGIN_PAYLOAD);
        }
        if (url.includes("/analyses/run_7")) {
          return jsonResponse(RUN_DETAIL);
        }
        if (url.includes("/analyses?")) {
          return jsonResponse({ runs: [], next_before_created_at: null });
        }
        return jsonResponse({}, 200);
      }),
    );

    render(
      <MemoryRouter initialEntries={["/analysis/run_7"]}>
        <AuthProvider>
          <LocationProbe />
          <App />
        </AuthProvider>
      </MemoryRouter>,
    );

    await waitFor(() =>
      expect(screen.getByRole("heading", { name: "登录页面" })).toBeInTheDocument(),
    );
    expect(screen.getByTestId("location")).toHaveTextContent("next=%2Fanalysis%2Frun_7");

    fireEvent.change(screen.getByLabelText("邮箱"), {
      target: { value: "analyst@acme.test" },
    });
    fireEvent.change(screen.getByLabelText("密码"), {
      target: { value: "tally-demo-2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: "登录" }));

    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent("/analysis/run_7"),
    );
    await waitFor(() =>
      expect(screen.getByText(/深链恢复的对账/)).toBeInTheDocument(),
    );
    const skipLink = screen.getByRole("link", { name: "跳到主要内容" });
    expect(skipLink).toHaveAttribute("href", "#main-content");
    await waitFor(() =>
      expect(screen.getByRole("main")).toHaveAttribute("id", "main-content"),
    );
  });
});
