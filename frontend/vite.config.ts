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
      // Set from the 2026-11-28 lazy-load baseline (lines 73.56%, branches
      // 75.57%, functions 76.4%). Keep a small margin for formatting-only
      // changes while still catching real regressions.
      thresholds: {
        lines: 72,
        statements: 72,
        functions: 75,
        branches: 74,
      },
    },
  },
});
