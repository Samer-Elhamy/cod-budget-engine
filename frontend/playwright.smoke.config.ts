import { defineConfig, devices } from "@playwright/test"
import path from "node:path"
import { fileURLToPath } from "node:url"

const frontendDir = path.dirname(fileURLToPath(import.meta.url))
const e2eDir = path.join(frontendDir, "../tests/e2e")

const baseURL = process.env.BASE_URL ?? "http://127.0.0.1:5173"

export default defineConfig({
  testDir: e2eDir,
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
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
        timeout: 120_000,
        env: {
          ...process.env,
          VITE_MOCK: "1",
          VITE_API_URL: "",
        },
      },
})