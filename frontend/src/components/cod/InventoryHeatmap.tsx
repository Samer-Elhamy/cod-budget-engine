import { cn } from "@/lib/utils"
import { useLanguage } from "@/i18n/LanguageProvider"

export function InventoryHeatmap({
  data,
}: {
  data: Record<string, Record<string, number>>
}) {
  const { t, direction } = useLanguage()
  const sizes = Array.from(
    new Set(Object.values(data).flatMap((row) => Object.keys(row))),
  )
  const max = Math.max(
    1,
    ...Object.values(data).flatMap((row) => Object.values(row)),
  )
  const textAlignment = direction === "rtl" ? "text-right" : "text-left"

  return (
    <div className="overflow-x-auto rounded-lg border">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b bg-muted/50">
            <th className={cn("p-2 font-medium", textAlignment)}>{t("dashboard.product")}</th>
            {sizes.map((size) => (
              <th key={size} className="p-2 text-center font-medium">
                {size}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {Object.entries(data).map(([product, bySize]) => (
            <tr key={product} className="border-b last:border-0">
              <td className={cn("whitespace-nowrap p-2", textAlignment)}>{product}</td>
              {sizes.map((size) => {
                const quantity = bySize[size] ?? 0
                const intensity = quantity / max
                return (
                  <td key={size} className="p-1">
                    <div
                      className={cn(
                        "rounded-md px-2 py-1 text-center tabular-nums",
                        quantity === 0 && "bg-destructive/15 text-destructive",
                        quantity > 0 && intensity < 0.25 && "bg-amber-500/20",
                        quantity > 0 && intensity >= 0.25 && "bg-emerald-500/25",
                      )}
                    >
                      {quantity}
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
