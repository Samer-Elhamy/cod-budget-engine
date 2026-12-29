import { http, HttpResponse } from "msw"
import type { AskResponse, UploadResult } from "@/api/types"
import {
  adminFlags,
  DEMO_CHANGELOG,
  DEMO_DASHBOARD,
  DEMO_EXPERIMENTS,
  DEMO_STORES,
  DEMO_SYSTEM,
  DEMO_USER,
  getPlan,
  recommendations,
  updateRecommendationStatus,
  setPlan,
} from "./data"

const API = "/api/v1"

function authed(request: Request): boolean {
  const h = request.headers.get("Authorization")
  return Boolean(h?.startsWith("Bearer "))
}

export const handlers = [
  http.get(`${API}/health`, () =>
    HttpResponse.json({ status: "ok" }),
  ),

  http.post(`${API}/login/access-token`, async ({ request }) => {
    const body = await request.text()
    const params = new URLSearchParams(body)
    const user = params.get("username")
    const pass = params.get("password")
    if (user === "buyer@demo.eg" && pass === "demo1234") {
      return HttpResponse.json({
        access_token: "mock-token-demo",
        token_type: "bearer",
      })
    }
    return HttpResponse.json({ detail: "بيانات الدخول غير صحيحة" }, { status: 400 })
  }),

  http.get(`${API}/users/me`, ({ request }) => {
    if (!authed(request)) {
      return HttpResponse.json({ detail: "غير مصرح" }, { status: 401 })
    }
    return HttpResponse.json(DEMO_USER)
  }),

  http.get(`${API}/stores`, ({ request }) => {
    if (!authed(request)) {
      return HttpResponse.json({ detail: "غير مصرح" }, { status: 401 })
    }
    return HttpResponse.json(DEMO_STORES)
  }),

  http.get(`${API}/stores/:id/dashboard`, ({ request }) => {
    if (!authed(request)) {
      return HttpResponse.json({ detail: "غير مصرح" }, { status: 401 })
    }
    return HttpResponse.json(DEMO_DASHBOARD)
  }),

  http.post(`${API}/stores/:id/uploads/:kind`, async ({ request }) => {
    if (!authed(request)) {
      return HttpResponse.json({ detail: "غير مصرح" }, { status: 401 })
    }
    const fd = await request.formData()
    const uploaded = fd.get("file")
    let bad = false
    if (uploaded instanceof File) {
      const text = await uploaded.text()
      bad = text.includes("BAD_ROW")
    }
    const result: UploadResult = bad
      ? {
          ok: false,
          rows: 2,
          errors: [
            {
              row: 3,
              column: "phone",
              message_ar: "رقم الهاتف غير صالح — يجب أن يبدأ بـ 01",
              message_en: "The phone number is invalid. It must start with 01.",
            },
            {
              row: 5,
              column: "sku",
              message_ar: "رمز المنتج مفقود",
              message_en: "Product SKU is missing.",
            },
          ],
        }
      : { ok: true, rows: 48, errors: [] }
    return HttpResponse.json(result)
  }),

  http.get(`${API}/stores/:id/plan`, ({ request }) => {
    if (!authed(request)) {
      return HttpResponse.json({ detail: "غير مصرح" }, { status: 401 })
    }
    return HttpResponse.json(getPlan())
  }),

  http.post(`${API}/stores/:id/plan/generate`, ({ request }) => {
    if (!authed(request)) {
      return HttpResponse.json({ detail: "غير مصرح" }, { status: 401 })
    }
    const p = getPlan()
    p.week_start = "2025-12-22"
    p.engine = adminFlags.ENGINE === "milp" ? "milp" : "a2"
    setPlan(p)
    return HttpResponse.json(p)
  }),

  http.get(`${API}/stores/:id/recommendations`, ({ request }) => {
    if (!authed(request)) {
      return HttpResponse.json({ detail: "غير مصرح" }, { status: 401 })
    }
    const url = new URL(request.url)
    const status = url.searchParams.get("status") ?? "pending"
    return HttpResponse.json(
      recommendations.filter((r) => r.status === status),
    )
  }),

  http.post(`${API}/recommendations/:rid/approve`, ({ params }) => {
    const rid = params.rid as string
    const rec = updateRecommendationStatus(rid, "approved")
    return HttpResponse.json(rec ?? { id: rid, status: "approved" })
  }),

  http.post(`${API}/recommendations/:rid/reject`, ({ params }) => {
    const rid = params.rid as string
    const rec = updateRecommendationStatus(rid, "rejected")
    return HttpResponse.json(rec ?? { id: rid, status: "rejected" })
  }),

  http.get(`${API}/stores/:id/changelog`, ({ request }) => {
    if (!authed(request)) {
      return HttpResponse.json({ detail: "غير مصرح" }, { status: 401 })
    }
    return HttpResponse.json(DEMO_CHANGELOG)
  }),

  http.get(`${API}/stores/:storeId/export/ads-manager.csv`, ({ request }) => {
    if (!authed(request)) {
      return new HttpResponse("unauthorized", { status: 401 })
    }
    const csv =
      "ad_set_id,budget,change_pct\nas-dress-summer,8500,0.18\nas-wide-pants,6200,-0.21\n"
    return new HttpResponse(csv, {
      headers: { "Content-Type": "text/csv; charset=utf-8" },
    })
  }),

  http.post(`${API}/stores/:id/messages`, () =>
    HttpResponse.json({ ok: true }),
  ),

  http.post(`${API}/stores/:id/ask`, async ({ request }) => {
    if (!authed(request)) {
      return HttpResponse.json({ detail: "غير مصرح" }, { status: 401 })
    }
    const body = (await request.json()) as { kind: string }
    const res: AskResponse = {
      causes_ranked: [
        {
          cause_id: "refusal_spike",
          prob: 0.42,
          evidence_ar: "رفض الإسكندرية ارتفع 4 نقاط مقارنة بالقاهرة",
          evidence_en: "Alexandria's refusal rate increased by 4 points compared with Cairo.",
        },
        {
          cause_id: "creative_fatigue",
          prob: 0.31,
          evidence_ar: "CTR انخفض 18% على إعلان الفساتين خلال 5 أيام",
          evidence_en: "CTR on the dress ad declined by 18% over five days.",
        },
        {
          cause_id: "stockout_risk",
          prob: 0.18,
          evidence_ar: "مقاس XL للفستان صفر — خسارة طلب محتمل",
          evidence_en: "Dress size XL is out of stock, which may result in a lost order.",
        },
      ],
      recommendation_ar:
        body.kind === "creative"
          ? "جرّب زاوية «قبل/بعد» مع عرض مقاسات واضح وشحن مجاني للاستبدال."
          : "ثبّت ميزانية بنطلون واسع، وزِد الفساتين تدريجيًا مع خصم تصريف XL.",
      recommendation_en:
        body.kind === "creative"
          ? "Test a before-and-after creative angle, show available sizes clearly, and highlight free exchanges."
          : "Keep the wide-pants budget stable and gradually increase dress spend with an approved XL clearance discount.",
      agent_trace: [
        {
          agent: "Orchestrator",
          role: "منسق",
          step: 1,
          content_summary: "تحليل أسبوع 15–22 ديسمبر",
          tokens_in: 1200,
          tokens_out: 180,
          cached: true,
          model: "gemini-flash",
          cost_usd: 0.0021,
        },
        {
          agent: "Analyst",
          role: "محلل",
          step: 2,
          content_summary: "ترتيب الأسباب مع أدلة من OR",
          tokens_in: 2400,
          tokens_out: 420,
          cached: false,
          model: "gpt-4o-mini",
          cost_usd: 0.0048,
        },
      ],
      tokens: { in: 3600, out: 600, cached: 1200 },
      cost_usd: 0.0069,
      mode: adminFlags.TEAM,
    }
    return HttpResponse.json(res)
  }),

  http.get(`${API}/experiments`, ({ request }) => {
    if (!authed(request)) {
      return HttpResponse.json({ detail: "غير مصرح" }, { status: 401 })
    }
    return HttpResponse.json({
      ...DEMO_EXPERIMENTS,
      updated_at: new Date().toISOString(),
    })
  }),

  http.get(`${API}/stores/:id/reports/monthly`, ({ request }) => {
    if (!authed(request)) {
      return HttpResponse.json({ detail: "غير مصرح" }, { status: 401 })
    }
    const url = new URL(request.url)
    const format = url.searchParams.get("format") ?? "html"
    const language = url.searchParams.get("language") ?? "en"
    if (format === "pdf") {
      return new HttpResponse("%PDF-1.4 mock", {
        headers: { "Content-Type": "application/pdf" },
      })
    }
    const html = language === "en"
      ? `<!DOCTYPE html><html lang="en" dir="ltr"><body><h1>Sample monthly report</h1><p>Profit after refusals and shipping: EGP 48,200</p></body></html>`
      : `<!DOCTYPE html><html lang="ar" dir="rtl"><body><h1>تقرير شهري تجريبي</h1><p>الربح بعد الرفض والشحن: ٤٨٬٢٠٠ جنيه</p></body></html>`
    return new HttpResponse(html, {
      headers: { "Content-Type": "text/html; charset=utf-8" },
    })
  }),

  http.get(`${API}/system/status`, ({ request }) => {
    if (!authed(request)) {
      return HttpResponse.json({ detail: "غير مصرح" }, { status: 401 })
    }
    return HttpResponse.json(DEMO_SYSTEM)
  }),

  http.get(`${API}/admin/flags`, ({ request }) => {
    if (!authed(request)) {
      return HttpResponse.json({ detail: "غير مصرح" }, { status: 401 })
    }
    return HttpResponse.json(adminFlags)
  }),

  http.put(`${API}/admin/flags`, async ({ request }) => {
    if (!authed(request)) {
      return HttpResponse.json({ detail: "غير مصرح" }, { status: 401 })
    }
    const body = (await request.json()) as typeof adminFlags
    Object.assign(adminFlags, body)
    return HttpResponse.json(adminFlags)
  }),

  http.post(`${API}/leads`, async () => HttpResponse.json({ ok: true })),
]