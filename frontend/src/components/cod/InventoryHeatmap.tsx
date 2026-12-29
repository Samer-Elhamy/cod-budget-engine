import { cn } from "@/lib/utils"\nimport { useLanguage } from "@/i18n/LanguageProvider"

export function InventoryHeatmap({
  data,
}: {
  data: Record<string, Record<string, number>>
}) {
  const sizes = Array.from(
    new Set(Object.values(data).flatMap((row) => Object.keys(row))),
  )
  const max = Math.max(
    1,
    ...Object.values(data).flatMap((row) => Object.values(row)),
  )

  return (
    <div className="overflow-x-auto rounded-lg border">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b bg-muted/50">
            <th className={`p-2 font-medium ${direction === "rtl" ? "text-right" : "text-left"}`}>{t("dashboard.product")}</th>
            {sizes.map((s) => (
              <th key={s} className="p-2 text-center font-medium">
                {s}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {Object.entries(data).map(([product, bySize]) => (
            <tr key={product} className="border-b last:border-0">
              <td className={`p-2 whitespace-nowrap ${direction === "rtl" ? "text-right" : "text-left"}`}>{product}</td>
              {sizes.map((size) => {
                const qty = bySize[size] ?? 0
                const intensity = qty / max
                return (
                  <td key={size} className="p-1">
                    <div
                      className={cn(
                        "rounded-md px-2 py-1 text-center tabular-nums",
                        qty === 0 && "bg-destructive/15 text-destructive",
                        qty > 0 && intensity < 0.25 && "bg-amber-500/20",
                        qty > 0 && intensity >= 0.25 && "bg-emerald-500/25",
                      )}
                    >
                      {qty}
                    </div>
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}