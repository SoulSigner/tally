import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { DrilldownPayload } from "../api/types";
import DrilldownPanel from "./DrilldownPanel";

const DRILLDOWN: DrilldownPayload = {
  dimension: "channel",
  rows: [
    {
      key: "ch-tmall",
      label: "天猫旗舰店",
      gross_bookings_cents: 258_815_180,
      order_count: 1280,
      share_basis_points: 2944,
    },
    {
      key: "ch-jd",
      label: "京东自营",
      gross_bookings_cents: 227_444_973,
      order_count: 1126,
      share_basis_points: 2587,
    },
    {
      key: "ch-store",
      label: "线下门店",
      gross_bookings_cents: 91_570_700,
      order_count: 441,
      share_basis_points: 1042,
    },
  ],
};

describe("DrilldownPanel", () => {
  it("renders one labelled bar per channel with its amount", () => {
    render(<DrilldownPanel drilldown={DRILLDOWN} />);

    expect(screen.getByRole("heading", { name: "渠道构成" })).toBeInTheDocument();
    expect(screen.getByText("天猫旗舰店")).toBeInTheDocument();
    expect(screen.getByText("¥2,588,151.80")).toBeInTheDocument();
    expect(screen.getByText("1,280 单")).toBeInTheDocument();

    const bars = screen.getAllByRole("progressbar");
    expect(bars).toHaveLength(3);
    expect(bars[0]).toHaveAttribute("aria-valuenow", "29");
    expect(bars[0]).toHaveAccessibleName("天猫旗舰店 订单成交额占比");
  });

  it("renders nothing without a breakdown", () => {
    const { container } = render(<DrilldownPanel drilldown={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("renders an empty state for an empty breakdown", () => {
    render(<DrilldownPanel drilldown={{ dimension: "channel", rows: [] }} />);
    expect(screen.getByText("本期没有渠道数据。")).toBeInTheDocument();
  });
});
