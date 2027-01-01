export type UserRole = "store_owner" | "media_buyer" | "operator" | "admin"

export interface StoreMembership {
  store_id: string
  store_name: string
  role: UserRole
}

export interface UserMe {
  id: string
  email: string
  full_name: string | null
  role: UserRole
  is_active: boolean
  is_superuser: boolean
  stores: StoreMembership[]
}

export interface Store {
  id: string
  name: string
  niche: string
  currency: "EGP"
}

export interface DashboardWeeklyPoint {
  week_start: string
  sales: number
  ad_spend: number
  profit: number | null
  refusal_rate: number | null
}

export interface StoreDashboard {
  sales: number | null
  refusal_rate: number | null
  inventory_by_size: Record<string, Record<string, number>>
  cash: { collected: number | null; pending: number | null }
  weekly: DashboardWeeklyPoint[]
}

export type UploadKind =
  | "orders"
  | "inventory"
  | "ad_spend"
  | "shipments"
  | "products"
  | "google_ads"
  | "meta_report"
  | "tiktok_report"

export interface UploadError {
  row: number
  column: string
  message_ar: string
  message_en?: string
  location_en?: string
}

export interface UploadResult {
  ok: boolean
  rows: number
  errors: UploadError[]
}

export interface PlanAllocation {
  ad_set_id: string
  ad_set_name?: string
  budget: number
  prev_budget: number
  change_pct: number
  reason_ar: string
  reason_en?: string
  reason_code: string
}

export interface PlanDiscount {
  product_id: string
  product_name?: string
  discount: number
  reason_ar: string
  reason_en?: string
}

export interface PlanExpected {
  profit: number
  cash_collected: number
  refusal_rate: number
  stockouts_avoided: number
  spend: number
}

export interface ValidatorViolation {
  code: string
  message_ar: string
  message_en?: string
}

export interface WeeklyPlanDecision {
  store_id: string
  week_start: string
  engine: string
  allocations: PlanAllocation[]
  discounts: PlanDiscount[]
  expected: PlanExpected
  validator: { passed: boolean; violations: ValidatorViolation[] }
  fallback?: { aggregate_mode: boolean; reason: string }
}

export interface Recommendation {
  id: string
  store_id: string
  kind: string
  title_ar: string
  detail_ar: string
  title_en?: string
  detail_en?: string
  status: "pending" | "approved" | "rejected"
  created_at: string
}

export interface ChangelogEntry {
  id: string
  at: string
  actor: string
  action_ar: string
  payload_summary_ar: string
  action_en?: string
  payload_summary_en?: string
}

export interface AgentTraceStep {
  agent: string
  role: string
  step: number
  content_summary: string
  tokens_in: number
  tokens_out: number
  cached: boolean
  model: string
  cost_usd: number
}

export interface AskResponse {
  causes_ranked: { cause_id: string; prob: number; evidence_ar: string; evidence_en?: string }[]
  recommendation_ar: string
  recommendation_en?: string
  agent_trace: AgentTraceStep[]
  tokens: { in: number; out: number; cached: number }
  cost_usd: number
  mode: string
}

export interface ExperimentsSummary {
  hypotheses: {
    id: string
    name: string
    result_ar: string
    winner: string | null
  }[]
  pareto_image_url: string
  factorial_image_url: string
  updated_at: string
}

export interface SystemComponent {
  component: string
  status: "stub" | "real"
  flag?: string
  version?: string
}

export interface AdminFlags {
  ENGINE: "a2" | "milp"
  TEAM: "d0" | "s" | "s_plus"
}

export interface LeadPayload {
  name: string
  phone: string
  store_url: string
  track: "tool" | "managed"
}

export interface TokenResponse {
  access_token: string
  token_type: string
}