import { describe, expect, it } from "vitest";

import css from "./global.css?raw";

const printBlock = css.slice(css.indexOf("@media print"));

describe("print stylesheet", () => {
  it("defines a print media block", () => {
    expect(css).toContain("@media print");
  });

  it("hides the app chrome so only the content is printed", () => {
    expect(printBlock).toContain(".topbar");
    expect(printBlock).toContain(".page-footer");
    expect(printBlock).toContain(".button-row");
  });

  it("keeps report content readable on paper", () => {
    expect(printBlock).toContain(".report");
    expect(printBlock).toContain("break-inside");
    expect(printBlock).toContain("@page");
  });
});
