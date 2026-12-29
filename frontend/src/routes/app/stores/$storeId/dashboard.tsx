import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  Bar,
  BarChart,
} from "recharts"
import { api } from "@/api"
import { InventoryHeatmap } from "@/components/cod/InventoryHeatmap"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { useLanguage } from "@/i18n/LanguageProvider"
import { formatEGP, formatPct } from "@/lib/format"

export const Route = createFileRoute("/app/stores/$storeId/dashboard")({
  component: DashboardPage,
})

function DashboardPage() {
  const { storeId } = Route.useParams()
  const { t, language, direction } = useLanguage()
  const { data, isLoading } = useQuery({
    queryKey: ["dashboard", storeId],
    queryFn: () => api.getDashboard(storeId),
  })

  if (isLoading || !data) return <p className="text-muted-foreground">{t("common.loading")}</p>

  const hasWeeklyProfit = data.weekly.some((point) => point.profit !== null)

  return (
    <div className="space-y-6" dir={direction}>
      <h1 className="text-2xl font-bold">{t("dashboard.title")}</h1>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat title={t("dashboard.salesPeriod")} value={formatEGP(data.sales, language)} />
        <Stat title={t("dashboard.refusalRate")} value={formatPct(data.refusal_rate, language)} />
        <Stat title={t("dashboard.cashCollected")} value={formatEGP(data.cash.collected, language)} />
        <Stat title={t("dashboard.cashPending")} value={formatEGP(data.cash.pending, language)} />
      </div>

      <Card>
        <CardHeader><CardTitle>{t("dashboard.weeklyPerformance")}</CardTitle></CardHeader>
        <CardContent className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data.weekly}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="week_start" />
              <YAxis />
              <Tooltip />
              <Legend />
              {hasWeeklyProfit && <Line type="monotone" dataKey="profit" name={t("dashboard.profit")} stroke="#0d9488" strokeWidth={2} />}
              <Line type="monotone" dataKey="ad_spend" name={t("dashboard.adSpend")} stroke="#f59e0b" />
            </LineChart>
          </ResponsiveContainer>
          {!hasWeeklyProfit && (
            <p className="mt-2 text-xs text-muted-foreground">
              {language === "ar"
                ? "لا تتوفر بيانات ربح أسبوعية موثوقة في البيانات المستوردة."
                : "Verified weekly profit data is not available in the imported records."}
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>{t("dashboard.weeklySales")}</CardTitle></CardHeader>
        <CardContent className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data.weekly}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="week_start" />
              <YAxis />
              <Tooltip />
              <Bar dataKey="sales" name={t("dashboard.sales")} fill="#0d9488" />
            </BarChart>
          </ResponsiveContainer>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>{t("dashboard.inventory")}</CardTitle></CardHeader>
        <CardContent><InventoryHeatmap data={data.inventory_by_size} /></CardContent>
      </Card>
    </div>
  )
}

function Stat({ title, value }: { title: string; value: string }) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-medium text-muted-foreground">{title}</CardTitle>
      </CardHeader>
      <CardContent><p className="text-2xl font-bold">{value}</p></CardContent>
    </Card>
  )
}
