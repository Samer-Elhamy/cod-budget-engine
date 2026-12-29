import { defineConfig, devices } from "@playwright/test"
import path from "node:path"

// The config is invoked from the frontend directory in CI. Resolve paths from
// the caller's working directory so Playwright does not depend on import.meta
// in a TypeScript config outside the frontend package's ESM scope.
const cwd = process.cwd()
const frontendDir = path.basename(cwd) === "frontend" ? cwd : path.join(cwd, "frontend")
const testDir = path.resolve(frontendDir, "../tests/e2e")

const baseURL = process.env.BASE_URL ?? "http://127.0.0.1:5173"

export default defineConfig({
  testDir,
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"], ["json", { outputFile: "test-results/report.json" }]],
  use: {
    ...devices["Desktop Chrome"],
    baseURL,
    trace: "on-first-retry",
  },
  webServer: process.env.BASE_URL
    ? undefined
    : {
        command: "npm run dev",
        cwd: frontendDir,
        url: baseURL,
        reuseExistingServer: !process.env.CI,
        env: {
          ...process.env,
          VITE_MOCK: "1",
          VITE_API_URL: "",
        },
      },
})
