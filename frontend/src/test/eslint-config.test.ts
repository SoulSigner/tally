import { ESLint } from "eslint";
import { describe, expect, it } from "vitest";

// This is a meta test for the lint setup itself: without eslint.config.js the
// linter has no rules and this assertion fails. A real `npm run lint` run stays
// the source of truth for the repository's own files.
describe("eslint config", () => {
  it("rejects an unused variable in a TypeScript module", async () => {
    const eslint = new ESLint();
    const [result] = await eslint.lintText("const unused = 1;\nexport const value = 2;\n", {
      filePath: "src/lintFixture.ts",
    });

    expect(result.messages.map((message) => message.ruleId)).toContain(
      "@typescript-eslint/no-unused-vars",
    );
  });
});
