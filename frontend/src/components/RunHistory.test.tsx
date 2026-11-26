import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import type { RunSummary } from "../api/types";
import RunHistory from "./RunHistory";

function makeRun(overrides: Partial<RunSummary> = {}): RunSummary {
  return {
    id: "run_a",
    status: "COMPLETED",
    current_stage: "COMPLETED",
    last_completed_stage: "report",
    question: "历史 A：2026-10 对账",
    period: "2026-10",
    locale: "zh-CN",
    attempt: 1,
    snapshot_id: "snap_a",
    rule_version: "v1.3",
    data_version: "seed-a",
    error_code: null,
    error_message: null,
    parent_run_id: null,
    is_demo: false,
    created_at: "2026-11-26T01:00:00Z",
    updated_at: "2026-11-26T01:01:00Z",
    ...overrides,
  };
}

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname}</output>;
}

function renderHistory(runs: RunSummary[], currentRunId?: string) {
  return render(
    <MemoryRouter initialEntries={["/analysis/run_current"]}>
      <LocationProbe />
      <Routes>
        <Route
          path="*"
          element={<RunHistory runs={runs} currentRunId={currentRunId} />}
        />
      </Routes>
    </MemoryRouter>,
  );
}

describe("RunHistory", () => {
  it("lists runs with their status label and question", () => {
    renderHistory([
      makeRun({ id: "run_a", question: "历史 A：2026-10 对账" }),
      makeRun({ id: "run_b", status: "BLOCKED", question: "历史 B：被阻断" }),
    ]);

    expect(screen.getByRole("heading", { name: "最近运行" })).toBeInTheDocument();
    expect(screen.getByText("历史 A：2026-10 对账")).toBeInTheDocument();
    expect(screen.getByText("已完成")).toBeInTheDocument();
    expect(screen.getByText("已阻断")).toBeInTheDocument();
  });

  it("opens a run through its deep link when clicked", () => {
    renderHistory([makeRun({ id: "run_b", question: "历史 B" })]);

    fireEvent.click(screen.getByRole("button", { name: /历史 B/ }));

    expect(screen.getByTestId("location")).toHaveTextContent("/analysis/run_b");
  });

  it("marks the run that is currently open", () => {
    renderHistory([makeRun({ id: "run_current", question: "当前运行" })], "run_current");

    expect(screen.getByRole("button", { name: /当前运行/ })).toHaveAttribute(
      "aria-current",
      "true",
    );
  });

  it("marks seeded demo runs so they are not mistaken for real work", () => {
    renderHistory([
      makeRun({ id: "run_demo_blocked", status: "BLOCKED", question: "演示样例：被阻断", is_demo: true }),
    ]);

    expect(screen.getByText("演示样例")).toBeInTheDocument();
    expect(screen.getByText("已阻断")).toBeInTheDocument();
  });

  it("shows an empty state before any run exists", () => {
    renderHistory([]);

    expect(screen.getByText("还没有历史运行。")).toBeInTheDocument();
  });

  it("offers a load-earlier action only while more pages exist", () => {
    const onLoadMore = vi.fn();
    const { rerender } = render(
      <MemoryRouter>
        <RunHistory runs={[makeRun({ question: "第一页" })]} hasMore onLoadMore={onLoadMore} />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole("button", { name: /加载更早/ }));
    expect(onLoadMore).toHaveBeenCalledTimes(1);

    rerender(
      <MemoryRouter>
        <RunHistory runs={[makeRun({ question: "第一页" })]} hasMore={false} onLoadMore={onLoadMore} />
      </MemoryRouter>,
    );
    expect(screen.queryByRole("button", { name: /加载更早/ })).not.toBeInTheDocument();
  });

  it("disables the load-earlier action while the page is loading", () => {
    render(
      <MemoryRouter>
        <RunHistory runs={[makeRun({ question: "任务在加载" })]} hasMore loadingMore onLoadMore={() => undefined} />
      </MemoryRouter>,
    );

    expect(screen.getByRole("button", { name: "加载中…" })).toBeDisabled();
  });
});
