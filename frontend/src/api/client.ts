import type {
  AdminFlags,
  AskResponse,
  ChangelogEntry,
  ExperimentsSummary,
  LeadPayload,
  Recommendation,
  Store,
  StoreDashboard,
  SystemComponent,
  TokenResponse,
  UploadKind,
  UploadResult,
  UserMe,
  WeeklyPlanDecision,
} from "./types"

const API_PREFIX = "/api/v1"

function baseUrl(): string {
  const url = import.meta.env.VITE_API_URL ?? ""
  return url.replace(/\/$/, "")
}

function authHeaders(): HeadersInit {
  const token = localStorage.getItem("access_token")
  const headers: Record<string, string> = {
    Accept: "application/json",
  }
  if (token) headers.Authorization = `Bearer ${token}`
  return headers
}

async function parseJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const text = await res.text()
    let detail = text || res.statusText || "Request failed."
    const language = localStorage.getItem("cod-language") === "ar" ? "ar" : "en"
    try {
      const payload = JSON.parse(text) as {
        detail?: unknown
        detail_en?: unknown
      }
      const selectedDetail = language === "en" && typeof payload.detail_en === "string"
        ? payload.detail_en
        : payload.detail
      if (typeof selectedDetail === "string") {
        detail = selectedDetail
      } else if (language === "en") {
        detail = "The request could not be completed. Review the submitted data and try again."
      } else if (selectedDetail !== undefined) {
        detail = JSON.stringify(selectedDetail)
      }
    } catch {
      if (language === "en") {
        detail = "The request could not be completed. Review the submitted data and try again."
      }
    }
    throw new Error(detail || res.statusText)
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

export const api = {
  async health(): Promise<{ status: string }> {
    const res = await fetch(`${baseUrl()}${API_PREFIX}/health`, {
      headers: authHeaders(),
    })
    return parseJson(res)
  },

  async login(username: string, password: string): Promise<TokenResponse> {
    const body = new URLSearchParams()
    body.set("username", username)
    body.set("password", password)
    const res = await fetch(`${baseUrl()}${API_PREFIX}/login/access-token`, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body,
    })
    return parseJson(res)
  },

  async getMe(): Promise<UserMe> {
    const res = await fetch(`${baseUrl()}${API_PREFIX}/users/me`, {
      headers: authHeaders(),
    })
    return parseJson(res)
  },

  async getStores(): Promise<Store[]> {
    const res = await fetch(`${baseUrl()}${API_PREFIX}/stores`, {
      headers: authHeaders(),
    })
    return parseJson(res)
  },

  async getDashboard(storeId: string): Promise<StoreDashboard> {
    const res = await fetch(
      `${baseUrl()}${API_PREFIX}/stores/${storeId}/dashboard`,
      { headers: authHeaders() },
    )
    return parseJson(res)
  },

  async uploadCsv(
    storeId: string,
    kind: UploadKind,
    file: File,
  ): Promise<UploadResult> {
    const fd = new FormData()
    fd.append("file", file)
    const res = await fetch(
      `${baseUrl()}${API_PREFIX}/stores/${storeId}/uploads/${kind}`,
      {
        method: "POST",
        headers: authHeaders(),
        body: fd,
      },
    )
    return parseJson(res)
  },

  async getPlan(storeId: string, week?: string): Promise<WeeklyPlanDecision> {
    const q = week ? `?week=${encodeURIComponent(week)}` : ""
    const res = await fetch(
      `${baseUrl()}${API_PREFIX}/stores/${storeId}/plan${q}`,
      { headers: authHeaders() },
    )
    return parseJson(res)
  },

  async generatePlan(storeId: string): Promise<WeeklyPlanDecision> {
    const res = await fetch(
      `${baseUrl()}${API_PREFIX}/stores/${storeId}/plan/generate`,
      { method: "POST", headers: authHeaders() },
    )
    return parseJson(res)
  },

  async getRecommendations(
    storeId: string,
    status = "pending",
  ): Promise<Recommendation[]> {
    const res = await fetch(
      `${baseUrl()}${API_PREFIX}/stores/${storeId}/recommendations?status=${status}`,
      { headers: authHeaders() },
    )
    return parseJson(res)
  },

  async approveRecommendation(rid: string): Promise<Recommendation> {
    const res = await fetch(
      `${baseUrl()}${API_PREFIX}/recommendations/${rid}/approve`,
      { method: "POST", headers: authHeaders() },
    )
    return parseJson(res)
  },

  async rejectRecommendation(
    rid: string,
    note: string,
  ): Promise<Recommendation> {
    const res = await fetch(
      `${baseUrl()}${API_PREFIX}/recommendations/${rid}/reject`,
      {
        method: "POST",
        headers: { ...authHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({ note }),
      },
    )
    return parseJson(res)
  },

  async getChangelog(storeId: string): Promise<ChangelogEntry[]> {
    const res = await fetch(
      `${baseUrl()}${API_PREFIX}/stores/${storeId}/changelog`,
      { headers: authHeaders() },
    )
    return parseJson(res)
  },

  async downloadAdsManagerCsv(storeId: string): Promise<Blob> {
    const res = await fetch(
      `${baseUrl()}${API_PREFIX}/stores/${storeId}/export/ads-manager.csv`,
      { headers: authHeaders() },
    )
    if (!res.ok) {
      await parseJson<never>(res)
    }
    return res.blob()
  },

  async postMessage(storeId: string, text: string): Promise<{ ok: boolean }> {
    const res = await fetch(
      `${baseUrl()}${API_PREFIX}/stores/${storeId}/messages`,
      {
        method: "POST",
        headers: { ...authHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      },
    )
    return parseJson(res)
  },

  async ask(
    storeId: string,
    question: string,
    kind: "diagnosis" | "creative",
  ): Promise<AskResponse> {
    const res = await fetch(`${baseUrl()}${API_PREFIX}/stores/${storeId}/ask`, {
      method: "POST",
      headers: { ...authHeaders(), "Content-Type": "application/json" },
      body: JSON.stringify({ question, kind }),
    })
    return parseJson(res)
  },

  async getExperiments(): Promise<ExperimentsSummary> {
    const res = await fetch(`${baseUrl()}${API_PREFIX}/experiments`, {
      headers: authHeaders(),
    })
    return parseJson(res)
  },

  async downloadMonthlyReport(
    storeId: string,
    month: string,
    format: "html" | "pdf",
    language: "ar" | "en" = "en",
  ): Promise<Blob> {
    const params = new URLSearchParams({ month, format, language })
    const res = await fetch(
      `${baseUrl()}${API_PREFIX}/stores/${storeId}/reports/monthly?${params.toString()}`,
      { headers: authHeaders() },
    )
    if (!res.ok) {
      await parseJson<never>(res)
    }
    return res.blob()
  },

  async getSystemStatus(): Promise<SystemComponent[]> {
    const res = await fetch(`${baseUrl()}${API_PREFIX}/system/status`, {
      headers: authHeaders(),
    })
    return parseJson(res)
  },

  async getAdminFlags(): Promise<AdminFlags> {
    const res = await fetch(`${baseUrl()}${API_PREFIX}/admin/flags`, {
      headers: authHeaders(),
    })
    return parseJson(res)
  },

  async putAdminFlags(flags: AdminFlags): Promise<AdminFlags> {
    const res = await fetch(`${baseUrl()}${API_PREFIX}/admin/flags`, {
      method: "PUT",
      headers: { ...authHeaders(), "Content-Type": "application/json" },
      body: JSON.stringify(flags),
    })
    return parseJson(res)
  },

  async postLead(payload: LeadPayload): Promise<{ ok: boolean }> {
    const res = await fetch(`${baseUrl()}${API_PREFIX}/leads`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })
    return parseJson(res)
  },
}