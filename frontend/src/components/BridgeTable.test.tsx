import { render, screen } from "@testing-library/react";

import type { BridgeRow } from "../api/types";
import BridgeTable from "./BridgeTable";

const ROWS: BridgeRow[] = [
  {
    bucket: "timing",
    label: "时间性差异",
    amount_cents: -18_000_000,
    count: 25,
    owner: "财务运营",
    share_basis_points: 4839,
    share_text: "48.4%",
  },
  {
    bucket: "duplicate",
    label: "重复结算",
    amount_cents: -6_100_000,
    count: 20,
    owner: "数据工程",
    share_basis_points: 1640,
    share_text: "16.4%",
  },
  {
    bucket: "refund",
    label: "退款确认差异",
    amount_cents: -9_200_000,
    count: 120,
    owner: "支付运营",
    share_basis_points: 2473,
    share_text: "24.7%",
  },
  {
    bucket: "fee",
    label: "手续费净额",
    amount_cents: -3_400_000,
    count: 4_325,
    owner: "财务运营",
    share_basis_points: 914,
    share_text: "9.1%",
  },
  {
    bucket: "rounding",
    label: "尾差",
    amount_cents: -500_000,
    count: 204,
    owner: "财务运营",
    share_basis_points: 134,
    share_text: "1.3%",
  },
];

describe("BridgeTable", () => {
  it("renders all five buckets with amounts, counts and owners", () => {
    render(<BridgeTable rows={ROWS} />);
    expect(screen.getAllByRole("row")).toHaveLength(6);
    for (const row of ROWS) {
      expect(screen.getByText(row.label)).toBeInTheDocument();
      expect(screen.getAllByText(row.owner).length).toBeGreaterThan(0);
    }
    expect(screen.getByText("-¥180,000.00")).toBeInTheDocument();
    expect(screen.getByText("-¥5,000.00")).toBeInTheDocument();
    expect(screen.getByText("48.4%")).toBeInTheDocument();
  });

  it("provides a caption for screen readers", () => {
    render(<BridgeTable rows={ROWS} />);
    expect(screen.getByText("五类差异桥金额与责任方")).toBeInTheDocument();
  });
});
