import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "../api/client";
import type { RunSummary } from "../api/types";
import ClarificationPanel from "./ClarificationPanel";

const RUN: RunSummary = {
  id: "run_demo_clarification",
  status: "NEEDS_CLARIFICATION",
  current_stage: "plan",
  last_completed_stage: null,
  question: "演示样例：请帮我对一下账",
  period: "2026-10",
  locale: "zh-CN",
  attempt: 1,
  snapshot_id: "snap",
  rule_version: "v1.3",
  data_version: "seed-1",
  error_code: "NEEDS_CLARIFICATION",
  error_message: "问题信息不足：请补充对账期间与差异口径。",
  parent_run_id: null,
  is_demo: true,
  created_at: "2026-11-26T01:00:00Z",
  updated_at: "2026-11-26T01:00:00Z",
};

function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname}</output>;
}

function renderPanel() {
  return render(
    <MemoryRouter initialEntries={["/analysis/run_demo_clarification"]}>
      <LocationProbe />
      <Routes>
        <Route path="*" element={<ClarificationPanel run={RUN} />} />
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("ClarificationPanel", () => {
  it("shows the clarification question from the run", () => {
    renderPanel();

    expect(screen.getByRole("heading", { name: "需要补充信息" })).toBeInTheDocument();
    expect(screen.getByText(/请补充对账期间与差异口径/)).toBeInTheDocument();
  });

  it("requires an answer before creating the child run", () => {
    const createRun = vi.spyOn(api, "createRun");
    renderPanel();

    fireEvent.click(screen.getByRole("button", { name: "提交补充信息" }));

    expect(screen.getByText("请输入补充说明")).toBeInTheDocument();
    expect(createRun).not.toHaveBeenCalled();
  });

  it("creates a child run with the parent id and the clarification", async () => {
    const createRun = vi.spyOn(api, "createRun").mockResolvedValue({
      run_id: "run_child_1",
      status: "QUEUED",
    });
    renderPanel();

    fireEvent.change(screen.getByLabelText("补充说明"), {
      target: { value: "期间 2026-10；按财务确认收入口径，差异按 5 类拆分。" },
    });
    fireEvent.click(screen.getByRole("button", { name: "提交补充信息" }));

    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent("/analysis/run_child_1"),
    );
    expect(createRun).toHaveBeenCalledTimes(1);
    const body = createRun.mock.calls[0][0];
    expect(body.parent_run_id).toBe("run_demo_clarification");
    expect(body.clarification).toContain("2026-10");
    expect(body.question).toContain("演示样例：请帮我对一下账");
    expect(body.period).toBe("2026-10");
  });

  it("shows an error when the child run cannot be created", async () => {
    vi.spyOn(api, "createRun").mockRejectedValue(new Error("创建失败"));
    renderPanel();

    fireEvent.change(screen.getByLabelText("补充说明"), { target: { value: "2026-10" } });
    fireEvent.click(screen.getByRole("button", { name: "提交补充信息" }));

    expect(await screen.findByText("创建失败")).toBeInTheDocument();
  });
});
