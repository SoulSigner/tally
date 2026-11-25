import { render, screen } from "@testing-library/react";

import type { Verification } from "../api/types";
import VerificationBadge from "./VerificationBadge";

const PASSED: Verification = { status: "PASSED", checks: [], residual_cents: 0 };
const FAILED: Verification = { status: "FAILED", checks: [], residual_cents: 12 };

describe("VerificationBadge", () => {
  it("shows the passed state with the residual", () => {
    render(<VerificationBadge verification={PASSED} runStatus="COMPLETED" />);
    expect(screen.getByText("独立验证通过")).toBeInTheDocument();
    expect(screen.getByText("残差 0 分")).toBeInTheDocument();
  });

  it("shows the failed state", () => {
    render(<VerificationBadge verification={FAILED} runStatus="COMPLETED" />);
    expect(screen.getByText("验证失败")).toBeInTheDocument();
  });

  it("shows the blocked state when the guard denied the query", () => {
    render(<VerificationBadge verification={null} runStatus="BLOCKED" />);
    expect(screen.getByText("查询被策略阻断")).toBeInTheDocument();
  });

  it("shows a pending state while verification has not run", () => {
    render(<VerificationBadge verification={null} runStatus="EXECUTING" />);
    expect(screen.getByText("等待验证")).toBeInTheDocument();
  });
});
