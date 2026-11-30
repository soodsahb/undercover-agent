// Settings for Vite, the tool that serves the dashboard while you develop, and for
// vitest, which runs the dashboard's tests.
//
// The `proxy` line is important: when the dashboard asks for /api/..., Vite passes
// the request on to the backend on port 8000. That way the browser only ever talks
// to one address. The e2e tests change the target with UNDERCOVER_API.

import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { "/api": process.env.UNDERCOVER_API ?? "http://127.0.0.1:8000" },
  },
  test: {
    environment: "jsdom",
    coverage: {
      include: ["src/**"],
      exclude: ["src/main.tsx"],
      thresholds: { statements: 80 },
    },
  },
});
