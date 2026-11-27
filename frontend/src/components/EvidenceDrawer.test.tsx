import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "../api/client";
import EvidenceDrawer from "./EvidenceDrawer";

afterEach(() => {
  vi.restoreAllMocks();
});

const EVIDENCE = {
  query_key: "control_totals",
  purpose: "control_totals",
  sql: "SELECT SUM(gross_amount_cents) FROM analytics.orders WHERE tenant_id = %(tenant_id)s",
  params: { tenant_id: "acme-retail", period: "2026-10" },
  sql_hash: "sql-hash",
  result: [{ gross_bookings_cents: 879200000 }],
  result_hash: "result-hash",
  snapshot_id: "snapshot-1",
  cost_estimate: 12.3,
  latency_ms: 42,
  row_count: 1,
};

function Harness() {
  const [queryKey, setQueryKey] = useState<string | null>(null);
  return (
    <div>
      <button type="button" onClick={() => setQueryKey("control_totals")}>
        打开证据
      </button>
      <EvidenceDrawer
        runId="run_1"
        queryKey={queryKey}
        onClose={() => setQueryKey(null)}
      />
    </div>
  );
}

describe("EvidenceDrawer", () => {
  it("renders nothing without a selected query", () => {
    render(<EvidenceDrawer runId="run_1" queryKey={null} onClose={() => undefined} />);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("loads SQL, params and hashes for the selected evidence", async () => {
    const spy = vi.spyOn(api, "getEvidence").mockResolvedValue(EVIDENCE);
    render(<EvidenceDrawer runId="run_1" queryKey="control_totals" onClose={() => undefined} />);
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    await waitFor(() => expect(spy).toHaveBeenCalledWith("run_1", "control_totals"));
    expect(await screen.findByText(/FROM analytics.orders/)).toBeInTheDocument();
    expect(screen.getByText("sql-hash")).toBeInTheDocument();
    expect(screen.getByText("result-hash")).toBeInTheDocument();
    expect(screen.getByText(/"tenant_id": "acme-retail"/)).toBeInTheDocument();
  });

  it("clears the previous evidence when the selected query changes", async () => {
    vi.spyOn(api, "getEvidence")
      .mockResolvedValueOnce(EVIDENCE)
      .mockReturnValueOnce(new Promise(() => undefined));
    const { rerender } = render(
      <EvidenceDrawer runId="run_1" queryKey="control_totals" onClose={() => undefined} />,
    );
    expect(await screen.findByText(/FROM analytics.orders/)).toBeInTheDocument();

    rerender(
      <EvidenceDrawer runId="run_1" queryKey="samples_timing" onClose={() => undefined} />,
    );

    expect(screen.queryByText(/FROM analytics.orders/)).not.toBeInTheDocument();
    expect(screen.getByText("samples_timing")).toBeInTheDocument();
  });

  it("calls onClose from the close button", async () => {
    vi.spyOn(api, "getEvidence").mockResolvedValue(EVIDENCE);
    const onClose = vi.fn();
    render(<EvidenceDrawer runId="run_1" queryKey="control_totals" onClose={onClose} />);
    await screen.findByRole("dialog");
    fireEvent.click(screen.getByRole("button", { name: "关闭证据" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("moves focus into the dialog when it opens", async () => {
    vi.spyOn(api, "getEvidence").mockResolvedValue(EVIDENCE);
    render(<Harness />);

    fireEvent.click(screen.getByRole("button", { name: "打开证据" }));
    const dialog = await screen.findByRole("dialog");

    expect(dialog).toContainElement(document.activeElement as HTMLElement);
  });

  it("keeps Tab inside the dialog and restores focus on close", async () => {
    vi.spyOn(api, "getEvidence").mockResolvedValue(EVIDENCE);
    render(<Harness />);
    const trigger = screen.getByRole("button", { name: "打开证据" });
    trigger.focus();

    fireEvent.click(trigger);
    const dialog = await screen.findByRole("dialog");
    const closeButton = screen.getByRole("button", { name: "关闭证据" });
    closeButton.focus();

    fireEvent.keyDown(document, { key: "Tab" });
    expect(dialog).toContainElement(document.activeElement as HTMLElement);

    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(document.activeElement).toBe(trigger);
  });
});
