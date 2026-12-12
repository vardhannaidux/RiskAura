import { defineConfig, devices } from "@playwright/test";

// Runs the dashboard dev server itself; the Compose stack (gateway, attack API, realtime, scoring) must be up.
// Skipped unless RISKAURA_E2E=1 (see tests/attack.spec.ts).
export default defineConfig({
  testDir: "./tests",
  timeout: 120_000,
  expect: { timeout: 60_000 },
  reporter: [["list"]],
  use: { baseURL: "http://localhost:5173", trace: "retain-on-failure", ...devices["Desktop Chrome"] },
  outputDir: "./test-results",
  webServer: {
    command: "npm --prefix .. run dev -- --port 5173 --strictPort",
    url: "http://localhost:5173",
    reuseExistingServer: true,
    timeout: 120_000,
  },
});
