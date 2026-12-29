import type {
  AdminFlags,
  ChangelogEntry,
  ExperimentsSummary,
  Recommendation,
  Store,
  StoreDashboard,
  SystemComponent,
  UserMe,
  WeeklyPlanDecision,
} from "@/api/types"

export const DEMO_USER: UserMe = {
  id: "u-demo",
  email: "buyer@demo.eg",
  full_name: "أحمد المنشاوي",
  role: "media_buyer",
  is_active: true,
  is_superuser: false,
  stores: [
    { store_id: "store-cairo-1", store_name: "ستايل كايرو", role: "media_buyer" },
    { store_id: "store-alex-2", store_name: "أزياء الإسكندرية", role: "media_buyer" },
  ],
}

export const DEMO_STORES: Store[] = [
  {
    id: "store-cairo-1",
    name: "ستايل كايرو",
    niche: "ملابس نسائي COD",
    currency: "EGP",
  },
  {
    id: "store-alex-2",
    name: "أزياء الإسكندرية",
    niche: "ملابس رجالي COD",
    currency: "EGP",
  },
]

export const DEMO_DASHBOARD: StoreDashboard = {
  sales: 284_500,
  refusal_rate: 0.182,
  inventory_by_size: {
    "فستان صيفي نقشة": { S: 12, M: 8, L: 3, XL: 0 },
    "بلوزة كتان": { S: 22, M: 15, L: 9, XL: 4 },
    "بنطلون واسع": { S: 5, M: 11, L: 14, XL: 6 },
    "تيشيرت قطن": { S: 30, M: 28, L: 19, XL: 7 },
  },
  cash: { collected: 198_200, pending: 86_300 },
  weekly: [
    { week_start: "2025-11-24", sales: 62_000, ad_spend: 18_500, profit: 11_200, refusal_rate: 0.19 },
    { week_start: "2025-12-01", sales: 68_400, ad_spend: 19_800, profit: 12_800, refusal_rate: 0.18 },
    { week_start: "2025-12-08", sales: 71_200, ad_spend: 20_100, profit: 13_100, refusal_rate: 0.175 },
    { week_start: "2025-12-15", sales: 82_900, ad_spend: 22_400, profit: 15_600, refusal_rate: 0.182 },
  ],
}

let planState: WeeklyPlanDecision = {
  store_id: "store-cairo-1",
  week_start: "2025-12-22",
  engine: "milp",
  allocations: [
    {
      ad_set_id: "as-dress-summer",
      ad_set_name: "فساتين صيفي — إنستا",
      budget: 8500,
      prev_budget: 7200,
      change_pct: 0.18,
      reason_ar: "مخزون M/L كافٍ ورفض أقل من المتوسط",
      reason_en: "Inventory coverage is sufficient and refusal is below the store average.",
      reason_code: "STOCK_OK_LOW_REFUSAL",
    },
    {
      ad_set_id: "as-wide-pants",
      ad_set_name: "بنطلون واسع — تيك توك",
      budget: 6200,
      prev_budget: 7800,
      change_pct: -0.21,
      reason_ar: "ROAS تحت العتبة مع رفض مرتفع على المقاس XL",
      reason_en: "Return on ad spend is below target, with elevated refusal on size XL.",
      reason_code: "ROAS_FLOOR",
    },
    {
      ad_set_id: "as-cotton-tee",
      ad_set_name: "تيشيرت قطن — ريتارجت",
      budget: 5100,
      prev_budget: 4500,
      change_pct: 0.13,
      reason_ar: "طلب مستقر ومخزون S/M عالي",
      reason_en: "Demand is stable and S/M inventory coverage is high.",
      reason_code: "STABLE_DEMAND",
    },
  ],
  discounts: [
    {
      product_id: "p-dress-summer",
      product_name: "فستان صيفي نقشة",
      discount: 0.2,
      reason_ar: "تصريف مخزون XL منتهي — خصم 20% لمدة أسبوع",
      reason_en: "A 20% discount is included in the approved plan to clear aged XL inventory for one week.",
    },
  ],
  expected: {
    profit: 16_400,
    cash_collected: 205_000,
    refusal_rate: 0.176,
    stockouts_avoided: 3,
    spend: 19_800,
  },
  validator: { passed: true, violations: [] },
  fallback: { aggregate_mode: false, reason: "" },
}

export function getPlan(): WeeklyPlanDecision {
  return structuredClone(planState)
}

export function setPlan(p: WeeklyPlanDecision) {
  planState = p
}

export let recommendations: Recommendation[] = [
  {
    id: "rec-1",
    store_id: "store-cairo-1",
    kind: "budget",
    title_ar: "زيادة ميزانية فساتين صيفي +18%",
    detail_ar: "بناءً على MILP مع قيود مخزون المقاسات",
    title_en: "Increase summer dress budget by 18%",
    detail_en: "Based on MILP allocation with size-level inventory constraints.",
    status: "pending",
    created_at: "2025-12-22T10:00:00Z",
  },
  {
    id: "rec-2",
    store_id: "store-cairo-1",
    kind: "discount",
    title_ar: "خصم 20% على فستان صيفي",
    detail_ar: "تصريف راكد قبل نفاد المقاس الأساسي",
    title_en: "20% discount on a summer dress",
    detail_en: "Clear slow-moving inventory before the core size runs out.",
    status: "pending",
    created_at: "2025-12-22T10:01:00Z",
  },
]

export function updateRecommendationStatus(
  id: string,
  status: "approved" | "rejected",
): Recommendation | undefined {
  const index = recommendations.findIndex((recommendation) => recommendation.id === id)
  if (index === -1) {
    return undefined
  }
  recommendations[index] = { ...recommendations[index], status }
  return recommendations[index]
}

export const DEMO_CHANGELOG: ChangelogEntry[] = [
  {
    id: "cl-1",
    at: "2025-12-15T14:22:00Z",
    actor: "أحمد المنشاوي",
    action_ar: "موافقة على توزيع أسبوعي",
    payload_summary_ar: "تعديل 3 مجموعات إعلانات",
    action_en: "Weekly allocation approved",
    payload_summary_en: "Updated 3 ad sets.",
  },
  {
    id: "cl-2",
    at: "2025-12-08T11:05:00Z",
    actor: "النظام",
    action_ar: "توليد خطة أسبوعية",
    payload_summary_ar: "محرك A2 — بدون مخالفات",
    action_en: "Weekly plan generated",
    payload_summary_en: "A2 engine — no constraint violations.",
  },
]

export const DEMO_EXPERIMENTS: ExperimentsSummary = {
  hypotheses: [
    { id: "H1", name: "تفوق MILP على التوزيع المتساوي", result_ar: "تحسن ربح +7.2%", winner: "B" },
    { id: "H2", name: "A2 مقابل MILP بلا طلب إضافي", result_ar: "MILP أفضل بهامش 0.06", winner: "B" },
    { id: "H3", name: "عدم دونية MILP (M=0.05)", result_ar: "مثبت إحصائيًا", winner: "B" },
    { id: "H4", name: "فريق S+ مقابل D0 للتشخيص", result_ar: "تحسن جودة السببية — تكلفة أعلى", winner: "S+" },
  ],
  pareto_image_url: "/mock/pareto.svg",
  factorial_image_url: "/mock/factorial.svg",
  updated_at: new Date().toISOString(),
}

export const DEMO_SYSTEM: SystemComponent[] = [
  { component: "محرك MILP (HiGHS)", status: "real", version: "0.1.0" },
  { component: "محرك A2 (قواعد)", status: "real", version: "0.1.0" },
  { component: "تقدير PyMC", status: "stub", flag: "ENGINE" },
  { component: "فريق LangGraph", status: "stub", flag: "TEAM" },
  { component: "بوابة LiteLLM", status: "stub" },
  { component: "موصل Meta API", status: "stub" },
  { component: "Presidio عربي", status: "stub" },
]

export let adminFlags: AdminFlags = { ENGINE: "milp", TEAM: "d0" }