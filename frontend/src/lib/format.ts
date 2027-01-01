export type FormatLanguage = "ar" | "en"

function localeOf(language: FormatLanguage) {
  return language === "ar" ? "ar-EG" : "en-EG"
}

export function formatEGP(value: number | null | undefined, language: FormatLanguage = "ar"): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—"
  return new Intl.NumberFormat(localeOf(language), {
    style: "currency",
    currency: "EGP",
    maximumFractionDigits: 0,
  }).format(value)
}

export function formatPct(value: number | null | undefined, language: FormatLanguage = "ar"): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—"
  return new Intl.NumberFormat(localeOf(language), {
    style: "percent",
    maximumFractionDigits: 1,
  }).format(value)
}

export function formatNum(value: number, language: FormatLanguage = "ar"): string {
  return new Intl.NumberFormat(localeOf(language)).format(value)
}

export function formatDate(value: string | Date, language: FormatLanguage = "ar"): string {
  return new Intl.DateTimeFormat(localeOf(language), {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(value instanceof Date ? value : new Date(value))
}

export function whatsappUrl(number?: string): string {
  const n = (number ?? import.meta.env.VITE_WHATSAPP_NUMBER ?? "201000000000")
    .replace(/\D/g, "")
  return `https://wa.me/${n}`
}
