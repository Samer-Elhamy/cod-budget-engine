import { expect, test } from "@playwright/test"

const apiBaseUrl = process.env.API_BASE_URL

test("production frontend loads and can call the Render API health endpoint", async ({ page }) => {
  if (!apiBaseUrl) {
    throw new Error("API_BASE_URL must point to the deployed Render API origin.")
  }

  const response = await page.goto("/")
  expect(response?.status()).toBe(200)
  await expect(page).toHaveTitle(/COD Budget Engine/)
  await expect(page.locator("#root > *").first()).toBeVisible({ timeout: 15_000 })

  await expect.poll(
    async () =>
      page.evaluate(async (baseUrl) => {
        try {
          const healthUrl = new URL("/api/v1/health", baseUrl)
          const healthResponse = await fetch(healthUrl, {
            headers: { Accept: "application/json" },
          })
          if (!healthResponse.ok) return false
          const payload = (await healthResponse.json()) as { status?: string }
          return payload.status === "ok"
        } catch {
          // Includes DNS/TLS/network errors and browser-enforced CORS failures.
          return false
        }
      }, apiBaseUrl),
    {
      timeout: 240_000,
      intervals: [5_000, 10_000, 15_000],
      message: "The production frontend must reach the Render API health endpoint through browser CORS.",
    },
  ).toBe(true)
})
