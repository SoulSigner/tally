import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import ErrorBoundary from "./ErrorBoundary";

function Flaky({ failures }: { failures: number }) {
  const [attempts] = useState(0);
  if (attempts < failures) {
    // Render-time throw, like a bad API payload reaching a component.
    throw new Error("bad payload");
  }
  return <p>内容已恢复</p>;
}

function Boom(): JSX.Element {
  throw new Error("bad payload");
}

describe("ErrorBoundary", () => {
  it("renders a recovery panel instead of a blank page", () => {
    render(
      <ErrorBoundary>
        <Boom />
      </ErrorBoundary>,
    );

    expect(screen.getByRole("alert")).toHaveTextContent("页面渲染出错");
    expect(screen.getByRole("button", { name: "重试" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "返回分析页" })).toHaveAttribute(
      "href",
      "/analysis",
    );
  });

  it("recovers when the child can render again", () => {
    let shouldThrow = true;
    function MaybeBoom(): JSX.Element {
      if (shouldThrow) {
        throw new Error("bad payload");
      }
      return <p>内容已恢复</p>;
    }

    render(
      <ErrorBoundary>
        <MaybeBoom />
      </ErrorBoundary>,
    );
    expect(screen.getByRole("alert")).toBeInTheDocument();

    shouldThrow = false;
    fireEvent.click(screen.getByRole("button", { name: "重试" }));

    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByText("内容已恢复")).toBeInTheDocument();
  });

  it("passes normal children through", () => {
    render(
      <ErrorBoundary>
        <Flaky failures={0} />
      </ErrorBoundary>,
    );

    expect(screen.getByText("内容已恢复")).toBeInTheDocument();
  });
});
