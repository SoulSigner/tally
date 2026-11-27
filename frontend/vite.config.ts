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
      // Set from the 2026-11-27 baseline (lines 66.3%, branches 74.4%,
      // functions 72.1%): a regression fails, but the threshold is not an
      // aspirational number that forces unrelated test churn.
      thresholds: {
        lines: 65,
        statements: 65,
        functions: 70,
        branches: 70,
      },
    },
  },
});
