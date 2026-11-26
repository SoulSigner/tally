import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "../api/client";
import type { RunSummary } from "../api/types";
import { useRunHistory } from "./useRunHistory";

function makeRun(id: string, createdAt: string): RunSummary {
  return {
    id,
    status: "COMPLETED",
    current_stage: "COMPLETED",
    last_completed_stage: "report",
    question: `run ${id}`,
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
    created_at: createdAt,
    updated_at: createdAt,
  };
}

function page(runs: RunSummary[], cursor: string | null) {
  return {
    runs,
    next_before_created_at: cursor,
    next_before_id: cursor === null ? null : `${cursor}-id`,
  };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("useRunHistory", () => {
  it("loads the first page and exposes the cursor", async () => {
    vi.spyOn(api, "listRuns").mockResolvedValue(
      page([makeRun("a", "2026-11-26T01:00:00Z"), makeRun("b", "2026-11-26T00:59:00Z")], "2026-11-26T00:59:00Z"),
    );
    const { result } = renderHook(() => useRunHistory(2));

    await waitFor(() => expect(result.current.loading).toBe(false));

    expect(result.current.runs.map((run) => run.id)).toEqual(["a", "b"]);
    expect(result.current.hasMore).toBe(true);
  });

  it("appends the next page using the composite cursor", async () => {
    const listRuns = vi
      .spyOn(api, "listRuns")
      .mockResolvedValueOnce(
        page([makeRun("a", "2026-11-26T01:00:00Z"), makeRun("b", "2026-11-26T00:59:00Z")], "2026-11-26T00:59:00Z"),
      )
      .mockResolvedValueOnce(page([makeRun("c", "2026-11-26T00:58:00Z")], null));
    const { result } = renderHook(() => useRunHistory(2));
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.hasMore).toBe(true);

    await act(async () => {
      await result.current.loadMore();
    });

    expect(listRuns).toHaveBeenCalledTimes(2);
    expect(listRuns).toHaveBeenLastCalledWith({
      limit: 2,
      beforeCreatedAt: "2026-11-26T00:59:00Z",
      beforeId: "2026-11-26T00:59:00Z-id",
    });
    expect(result.current.runs.map((run) => run.id)).toEqual(["a", "b", "c"]);
    expect(result.current.hasMore).toBe(false);
  });

  it("keeps the loaded rows when a later page fails", async () => {
    vi.spyOn(api, "listRuns")
      .mockResolvedValueOnce(
        page([makeRun("a", "2026-11-26T01:00:00Z")], "2026-11-26T01:00:00Z"),
      )
      .mockRejectedValueOnce(new Error("网络错误"));
    const { result } = renderHook(() => useRunHistory(2));
    await waitFor(() => expect(result.current.loading).toBe(false));

    await act(async () => {
      await result.current.loadMore();
    });

    expect(result.current.runs.map((run) => run.id)).toEqual(["a"]);
    expect(result.current.error).toBe("网络错误");
  });
});
