import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import EvaluationPage from "./EvaluationPage";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function summary(metrics: Record<string, number>) {
  return {
    available: true,
    generated_at: "2026-11-27T11:06:15Z",
    provider: "mock",
    dataset: { rule_version: "v1.3", data_version: "seed-20261125-r1" },
    metrics,
    standard: { total: 20, passed: 20 },
    attacks: { total: 12, intercepted: 12, cases: [] },
    false_positives: [],
    failures: [],
  };
}

function stubEval(payload: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      if (String(input).includes("/eval/summary")) {
        return jsonResponse(payload);
      }
      return jsonResponse({}, 200);
    }),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("EvaluationPage completion/refusal split", () => {
  it("shows the 18 completion cases separately from the 2 refusals", async () => {
    stubEval(
      summary({
        completion_rate: 1,
        bucket_accuracy: 1,
        attacks_intercepted: 12,
        false_positives: 0,
        p50_latency_ms: 523,
        p90_latency_ms: 575,
        p95_latency_ms: 603,
        positive_total: 18,
        positive_passed: 18,
        refusal_total: 2,
        refusal_passed: 2,
        claim_traceability: 1,
      }),
    );

    render(
      <MemoryRouter>
        <EvaluationPage />
      </MemoryRouter>,
    );

    await waitFor(() => expect(screen.getByText(/完成类 18\/18/)).toBeInTheDocument());
    expect(screen.getByText(/拒绝类 2\/2/)).toBeInTheDocument();
    expect(screen.getByText("P50 延迟")).toBeInTheDocument();
    expect(screen.getByText("P90 延迟")).toBeInTheDocument();
  });

  it("still renders an older report without the split fields", async () => {
    stubEval(
      summary({
        completion_rate: 1,
        bucket_accuracy: 1,
        attacks_intercepted: 12,
        false_positives: 0,
        p95_latency_ms: 603,
      }),
    );

    render(
      <MemoryRouter>
        <EvaluationPage />
      </MemoryRouter>,
    );

    await waitFor(() =>
      expect(screen.getByText(/标准题完成率（20\/20）/)).toBeInTheDocument(),
    );
    expect(screen.queryByText(/完成类/)).not.toBeInTheDocument();
  });
});
