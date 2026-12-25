import { expect, test } from "@playwright/test"
import fs from "node:fs"
import os from "node:os"
import path from "node:path"

test("login → upload CSV → generate plan → approve", async ({ page }) => {
  await page.goto("/login")
  await page.getByTestId("email-input").fill("buyer@demo.eg")
  await page.getByTestId("password-input").fill("demo1234")
  await page.getByRole("button", { name: "تسجيل الدخول" }).click()

  await expect(page).toHaveURL(/\/app/)
  await page.goto("/app/stores/store-cairo-1/upload")

  const csvPath = path.join(os.tmpdir(), `cod-orders-${Date.now()}.csv`)
  fs.writeFileSync(
    csvPath,
    "order_id,sku,size,qty,phone,status\n1,SKU1,M,1,01000000000,delivered\n",
    "utf8",
  )

  await page.getByTestId("csv-file").setInputFiles(csvPath)
  await page.getByTestId("upload-submit").click()
  await expect(page.getByText(/تم استيراد|ناجح/)).toBeVisible({ timeout: 15_000 })

  await page.goto("/app/stores/store-cairo-1/plan")
  await page.getByTestId("generate-plan").click()
  await expect(page.getByText("توزيع الميزانية")).toBeVisible()

  const approve = page.getByTestId("approve-rec-1")
  if (await approve.isVisible()) {
    await approve.click()
    await expect(page.getByText("لا توصيات معلّقة")).toBeVisible({ timeout: 10_000 })
  }
})