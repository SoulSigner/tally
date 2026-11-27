import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "../api/client";
import ReportPanel from "./ReportPanel";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("ReportPanel", () => {
  it("disables the report button until the run is verified", () => {
    render(<ReportPanel runId="run_1" reportUrl={null} />);
    expect(screen.getByRole("button", { name: /查看报告/ })).toBeDisabled();
  });

  it("loads and renders the verified markdown report", async () => {
    const spy = vi.spyOn(api, "getReport").mockResolvedValue({
      run_id: "run_1",
      markdown: "# 2026-10 收入对账报告\n\n- 总差额：-¥372,000.00",
      structured: {},
      claim_refs: ["C0"],
      rule_version: "v1.3",
      snapshot_id: "snap",
    });
    render(<ReportPanel runId="run_1" reportUrl="/api/v1/analyses/run_1/report" />);
    fireEvent.click(screen.getByRole("button", { name: /查看报告/ }));
    await waitFor(() => expect(spy).toHaveBeenCalledWith("run_1"));
    expect(await screen.findByRole("heading", { name: "2026-10 收入对账报告" })).toBeInTheDocument();
    expect(screen.getByText(/总差额：-¥372,000.00/)).toBeInTheDocument();
  });

  it("shows an error state when the report request fails", async () => {
    vi.spyOn(api, "getReport").mockRejectedValue(new Error("报告未就绪"));
    render(<ReportPanel runId="run_1" reportUrl="/api/v1/analyses/run_1/report" />);
    fireEvent.click(screen.getByRole("button", { name: /查看报告/ }));
    expect(await screen.findByText("报告加载失败")).toBeInTheDocument();
    expect(screen.getByText("报告未就绪")).toBeInTheDocument();
  });

  it("does not keep the previous run's report after switching runs", async () => {
    vi.spyOn(api, "getReport").mockResolvedValue({
      run_id: "run_1",
      markdown: "# 2026-10 旧报告\n\n- 旧数字：-¥372,000.00",
      structured: {},
      claim_refs: ["C0"],
      rule_version: "v1.3",
      snapshot_id: "snap",
    });
    const { rerender } = render(
      <ReportPanel runId="run_1" reportUrl="/api/v1/analyses/run_1/report" />,
    );

    fireEvent.click(screen.getByRole("button", { name: /查看报告/ }));
    expect(await screen.findByText(/旧数字/)).toBeInTheDocument();

    rerender(<ReportPanel runId="run_2" reportUrl="/api/v1/analyses/run_2/report" />);

    expect(screen.queryByText(/旧数字/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /查看报告/ })).toBeEnabled();
  });

  it("exposes a print action that uses the print stylesheet", async () => {
    vi.spyOn(api, "getReport").mockResolvedValue({
      run_id: "run_1",
      markdown: "# 2026-10 收入对账报告\n\n- 总差额：-¥372,000.00",
      structured: {},
      claim_refs: ["C0"],
      rule_version: "v1.3",
      snapshot_id: "snap",
    });
    const printMock = vi.fn();
    vi.stubGlobal("print", printMock);
    render(<ReportPanel runId="run_1" reportUrl="/api/v1/analyses/run_1/report" />);

    fireEvent.click(screen.getByRole("button", { name: /查看报告/ }));
    await screen.findByRole("heading", { name: "2026-10 收入对账报告" });
    fireEvent.click(screen.getByRole("button", { name: /打印/ }));

    expect(printMock).toHaveBeenCalledTimes(1);
  });
});
