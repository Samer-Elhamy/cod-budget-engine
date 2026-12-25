import { createRequire } from "node:module"
import path from "node:path"
import { fileURLToPath } from "node:url"

const require = createRequire(
  path.join(path.dirname(fileURLToPath(import.meta.url)), "../../frontend/package.json"),
)
const { defineConfig, devices } = require("@playwright/test") as typeof import("@playwright/test")

const root = path.dirname(fileURLToPath(import.meta.url))
const frontendDir = path.join(root, "../../frontend")

const baseURL = process.env.BASE_URL ?? "http://127.0.0.1:5173"

export default defineConfig({
  testDir: root,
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