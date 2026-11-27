import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "../api/client";
import type { RunDetail } from "../api/types";
import { useRunPolling } from "./useRunPolling";

function detail(status: RunDetail["run"]["status"]): RunDetail {
  return {
    run: {
      id: "run_test",
      status,
      current_stage: status === "COMPLETED" ? "COMPLETED" : "EXECUTING",
      last_completed_stage: status === "COMPLETED" ? "report" : "govern",
      question: "对账",
      period: "2026-10",
      locale: "zh-CN",
      attempt: 1,
      snapshot_id: "snap",
      rule_version: "v1.3",
      data_version: "seed-1",
      error_code: null,
      error_message: null,
      parent_run_id: null,
      is_demo: false,
      created_at: "2026-11-26T00:00:00Z",
      updated_at: "2026-11-26T00:00:00Z",
    },
    events: [],
    claims: [],
    kpis: null,
    bridge: null,
    verification: null,
    report_url: null,
    drilldown: null,
    links: { self: "/api/v1/analyses/run_test", events: "/events" },
  };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  Reflect.deleteProperty(document, "visibilityState");
});

describe("useRunPolling", () => {
  it("clears the previous run while the next one loads", async () => {
    vi.spyOn(api, "getRun").mockImplementation((runId) =>
      runId === "run_1" ? Promise.resolve(detail("COMPLETED")) : new Promise(() => undefined),
    );
    const { result, rerender } = renderHook(
      ({ runId }: { runId: string }) => useRunPolling(runId, 10),
      { initialProps: { runId: "run_1" } },
    );
    await waitFor(() => expect(result.current.detail).not.toBeNull());

    rerender({ runId: "run_2" });

    expect(result.current.detail).toBeNull();
    expect(result.current.loading).toBe(true);
  });

  it("does not poll while the tab is hidden", async () => {
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "hidden",
    });
    const spy = vi.spyOn(api, "getRun").mockResolvedValue(detail("RUNNING"));

    renderHook(() => useRunPolling("run_test", 10));
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(spy).not.toHaveBeenCalled();

    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "visible",
    });
    document.dispatchEvent(new Event("visibilitychange"));

    await waitFor(() => expect(spy).toHaveBeenCalled());
  });

  it("backs off exponentially after a failed request", async () => {
    vi.useFakeTimers();
    const spy = vi.spyOn(api, "getRun").mockRejectedValue(new Error("网络错误"));
    const { result } = renderHook(() => useRunPolling("run_test", 1000));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(spy).toHaveBeenCalledTimes(1);
    expect(result.current.error).toBe("网络错误");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(spy).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it("stops polling once the run reaches a terminal state", async () => {
    const spy = vi.spyOn(api, "getRun").mockResolvedValue(detail("COMPLETED"));
    const { result } = renderHook(() => useRunPolling("run_test", 10));
    await waitFor(() => expect(result.current.detail).not.toBeNull());
    await new Promise((resolve) => setTimeout(resolve, 40));
    expect(spy).toHaveBeenCalledTimes(1);
  });

  it("keeps polling while the run is still executing", async () => {
    const spy = vi
      .spyOn(api, "getRun")
      .mockResolvedValueOnce(detail("RUNNING"))
      .mockResolvedValue(detail("COMPLETED"));
    const { result } = renderHook(() => useRunPolling("run_test", 10));
    await waitFor(() => expect(result.current.detail?.run.status).toBe("COMPLETED"));
    expect(spy.mock.calls.length).toBeGreaterThanOrEqual(2);
  });

  it("exposes an error message when the request fails", async () => {
    vi.spyOn(api, "getRun").mockRejectedValue(new Error("网络错误"));
    const { result } = renderHook(() => useRunPolling("run_test", 1000));
    await waitFor(() => expect(result.current.error).toBe("网络错误"));
  });
});
