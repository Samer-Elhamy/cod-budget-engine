const egp = new Intl.NumberFormat("ar-EG", {
  style: "currency",
  currency: "EGP",
  maximumFractionDigits: 0,
})

const pct = new Intl.NumberFormat("ar-EG", {
  style: "percent",
  maximumFractionDigits: 1,
})

const num = new Intl.NumberFormat("ar-EG")

export function formatEGP(value: number): string {
  return egp.format(value)
}

export function formatPct(value: number): string {
  return pct.format(value)
}

export function formatNum(value: number): string {
  return num.format(value)
}

export function whatsappUrl(number?: string): string {
  const n = (number ?? import.meta.env.VITE_WHATSAPP_NUMBER ?? "201000000000")
    .replace(/\D/g, "")
  return `https://wa.me/${n}`
}