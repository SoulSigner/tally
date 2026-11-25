import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import GovernancePage from "./GovernancePage";

const ENTRY_HASH = `abc123${"0".repeat(58)}`;

const CATALOG = {
  currency: "CNY",
  rule_version: "v1.3",
  supported_periods: ["2026-10"],
  metrics: [],
  buckets: [],
};

const AUDIT = {
  events: [
    {
      id: 7,
      tenant_id: "acme-retail",
      actor_id: null,
      run_id: "run_chain_7",
      action: "analysis.create",
      resource: "run:run_chain_7",
      decision: "ALLOW",
      detail: {},
      created_at: "2026-11-26T01:00:00Z",
      prev_hash: "0".repeat(64),
      entry_hash: ENTRY_HASH,
    },
  ],
  next_before_id: 7,
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("GovernancePage audit chain", () => {
  it("shows the entry hash so a tampered row can be pointed at", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/catalog/metrics")) {
          return jsonResponse(CATALOG);
        }
        if (url.includes("/audit")) {
          return jsonResponse(AUDIT);
        }
        return jsonResponse({}, 200);
      }),
    );

    render(
      <MemoryRouter>
        <GovernancePage />
      </MemoryRouter>,
    );

    await waitFor(() => expect(screen.getByText("analysis.create")).toBeInTheDocument());
    expect(screen.getByTitle(ENTRY_HASH)).toHaveTextContent("abc1230000");
  });
});
