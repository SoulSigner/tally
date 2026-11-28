import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: true,
    coverage: {
      provider: "v8",
      reporter: ["text", "json-summary"],
      // Set from the 2026-11-28 baseline (lines 74.95%, branches 75.0%,
      // functions 77.0%). Keep a small margin so formatting-only changes do
      // not fail the build, while real regressions do.
      thresholds: {
        lines: 74,
        statements: 74,
        functions: 75,
        branches: 74,
      },
    },
  },
});
