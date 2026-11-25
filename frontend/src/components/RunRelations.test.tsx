import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { RunSummary } from "../api/types";
import RunRelations from "./RunRelations";

function makeRun(overrides: Partial<RunSummary> = {}): RunSummary {
  return {
    id: "run_child",
    status: "COMPLETED",
    current_stage: "COMPLETED",
    last_completed_stage: "report",
    question: "子 run",
    period: "2026-10",
    locale: "zh-CN",
    attempt: 1,
    snapshot_id: "snap",
    rule_version: "v1.3",
    data_version: "seed-1",
    error_code: null,
    error_message: null,
    parent_run_id: "run_parent",
    is_demo: false,
    created_at: "2026-11-26T01:00:00Z",
    updated_at: "2026-11-26T01:00:00Z",
    ...overrides,
  };
}

describe("RunRelations", () => {
  it("links back to the parent run", () => {
    render(
      <MemoryRouter>
        <RunRelations run={makeRun()} childRuns={[]} />
      </MemoryRouter>,
    );

    expect(screen.getByRole("link", { name: /父 run/ })).toHaveAttribute(
      "href",
      "/analysis/run_parent",
    );
  });

  it("lists child runs created from a clarification", () => {
    render(
      <MemoryRouter>
        <RunRelations
          run={makeRun({ id: "run_parent", parent_run_id: null })}
          childRuns={[makeRun({ id: "run_child_1" })]}
        />
      </MemoryRouter>,
    );

    expect(screen.getByRole("link", { name: /run_child_1/ })).toHaveAttribute(
      "href",
      "/analysis/run_child_1",
    );
  });

  it("renders nothing when the run has no relations", () => {
    const { container } = render(
      <MemoryRouter>
        <RunRelations run={makeRun({ parent_run_id: null })} childRuns={[]} />
      </MemoryRouter>,
    );

    expect(container).toBeEmptyDOMElement();
  });
});
