import type { AskResponse, UploadResult } from "./types"
import {
  adminFlags,
  DEMO_CHANGELOG,
  DEMO_DASHBOARD,
  DEMO_EXPERIMENTS,
  DEMO_STORES,
  DEMO_SYSTEM,
  DEMO_USER,
  getPlan,
  getRecommendations,
  setPlan,
  setRecommendationStatus,
} from "@/mocks/data"
import type { httpApi } from "./client"

function authed(): void {
  if (!localStorage.getItem("access_token")) {
    throw new Error("غير مصرح")
  }
}

const DEMO_ADS_MANAGER_CSV =
  "ad_set_id,budget,change_pct\nas-dress-summer,8500,0.18\nas-wide-pants,6200,-0.21\n"

function demoMonthlyReportHtml(month: string): string {
  return `<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="utf-8"/><title>تقرير ${month}</title></head><body><h1>تقرير شهري تجريبي — ${month}</h1><p>الربح بعد الرفض والشحن: ٤٨٬٢٠٠ جنيه</p><p>محرك ميزانية COD · عرض تجريبي</p></body></html>`
}

const DEMO_MONTHLY_REPORT_PDF_B64 = btoa("%PDF-1.4 mock monthly report")

export const mockApi: typeof httpApi = {
  async health() {
    return { status: "ok" }
  },

  async login(username, password) {
    if (username === "buyer@demo.eg" && password === "demo1234") {
      return { access_token: "mock-token-demo", token_type: "bearer" }
    }
    throw new Error("بيانات الدخول غير صحيحة")
  },

  async getMe() {
    authed()
    return DEMO_USER
  },

  async getStores() {
    authed()
    return DEMO_STORES
  },

  async getDashboard(_storeId) {
    authed()
    return DEMO_DASHBOARD
  },

  async uploadCsv(_storeId, _kind, file) {
    authed()
    const text = await file.text()
    const result: UploadResult = text.includes("BAD_ROW")
      ? {
          ok: false,
          rows: 2,
          errors: [
            {
              row: 3,
              column: "phone",
              message_ar: "رقم الهاتف غير صالح — يجب أن يبدأ بـ 01",
            },
          ],
        }
      : { ok: true, rows: 48, errors: [] }
    return result
  },

  async getPlan(_storeId) {
    authed()
    return getPlan()
  },

  async generatePlan(_storeId) {
    authed()
    const p = getPlan()
    p.engine = adminFlags.ENGINE === "milp" ? "milp" : "a2"
    setPlan(p)
    return p
  },

  async getRecommendations(_storeId, status = "pending") {
    authed()
    return getRecommendations().filter((r) => r.status === status)
  },

  async approveRecommendation(rid) {
    authed()
    const rec = setRecommendationStatus(rid, "approved")
    if (!rec) throw new Error("التوصية غير موجودة")
    return rec
  },

  async rejectRecommendation(rid, _note) {
    authed()
    const rec = setRecommendationStatus(rid, "rejected")
    if (!rec) throw new Error("التوصية غير موجودة")
    return rec
  },

  async getChangelog(_storeId) {
    authed()
    return DEMO_CHANGELOG
  },

  exportAdsManagerUrl(_storeId) {
    return `data:text/csv;charset=utf-8,${encodeURIComponent(DEMO_ADS_MANAGER_CSV)}`
  },

  async postMessage() {
    authed()
    return { ok: true }
  },

  async ask(_storeId, _question, kind) {
    authed()
    const res: AskResponse = {
      causes_ranked: [
        {
          cause_id: "refusal_spike",
          prob: 0.42,
          evidence_ar: "رفض الإسكندرية ارتفع 4 نقاط",
        },
      ],
      recommendation_ar:
        kind === "creative"
          ? "جرّب زاوية قبل/بعد مع مقاسات واضحة."
          : "ثبّت ميزانية البنطلون وزِد الفساتين تدريجيًا.",
      agent_trace: [
        {
          agent: "Orchestrator",
          role: "منسق",
          step: 1,
          content_summary: "تحليل أسبوعي",
          tokens_in: 1200,
          tokens_out: 180,
          cached: true,
          model: "gemini-flash",
          cost_usd: 0.002,
        },
      ],
      tokens: { in: 1200, out: 180, cached: 1200 },
      cost_usd: 0.002,
      mode: adminFlags.TEAM,
    }
    return res
  },

  async getExperiments() {
    authed()
    return { ...DEMO_EXPERIMENTS, updated_at: new Date().toISOString() }
  },

  monthlyReportUrl(_storeId, month, format) {
    if (format === "pdf") {
      return `data:application/pdf;base64,${DEMO_MONTHLY_REPORT_PDF_B64}`
    }
    return `data:text/html;charset=utf-8,${encodeURIComponent(demoMonthlyReportHtml(month))}`
  },

  async getSystemStatus() {
    authed()
    return DEMO_SYSTEM
  },

  async getAdminFlags() {
    authed()
    return { ...adminFlags }
  },

  async putAdminFlags(flags) {
    authed()
    Object.assign(adminFlags, flags)
    return { ...adminFlags }
  },

  async postLead() {
    return { ok: true }
  },
}