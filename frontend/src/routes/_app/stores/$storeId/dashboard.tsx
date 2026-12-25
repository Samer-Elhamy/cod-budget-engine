import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"
import { api } from "@/api"
import { InventoryHeatmap } from "@/components/cod/InventoryHeatmap"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { formatEGP, formatPct } from "@/lib/format"

export const Route = createFileRoute("/_app/stores/$storeId/dashboard")({
  component: DashboardPage,
})

function DashboardPage() {
  const { storeId } = Route.useParams()
  const { data, isLoading } = useQuery({
    queryKey: ["dashboard", storeId],
    queryFn: () => api.getDashboard(storeId),
  })

  if (isLoading || !data) {
    return <p className="text-muted-foreground">جاري التحميل…</p>
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">لوحة المتجر</h1>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat title="مبيعات الفترة" value={formatEGP(data.sales)} />
        <Stat title="نسبة الرفض" value={formatPct(data.refusal_rate)} />
        <Stat
          title="كاش محصّل"
          value={formatEGP(data.cash.collected)}
        />
        <Stat title="كاش معلّق" value={formatEGP(data.cash.pending)} />
      </div>

      <Card>
        <CardHeader>
          <CardTitle>أداء أسبوعي</CardTitle>
        </CardHeader>
        <CardContent className="h-72">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data.weekly}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="week_start" />
              <YAxis />
              <Tooltip />
              <Legend />
              <Line
                type="monotone"
                dataKey="profit"
                name="ربح"
                stroke="#0d9488"
                strokeWidth={2}
              />
              <Line
                type="monotone"
                dataKey="ad_spend"
                name="صرف إعلانات"
                stroke="#f59e0b"
              />
            </LineChart>
          </ResponsiveContainer>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>مبيعات أسبوعية</CardTitle>
        </CardHeader>
        <CardContent className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data.weekly}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="week_start" />
              <YAxis />
              <Tooltip />
              <Bar dataKey="sales" name="مبيعات" fill="#0d9488" />
            </BarChart>
          </ResponsiveContainer>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>مخزون بالمقاس</CardTitle>
        </CardHeader>
        <CardContent>
          <InventoryHeatmap data={data.inventory_by_size} />
        </CardContent>
      </Card>
    </div>
  )
}

function Stat({ title, value }: { title: string; value: string }) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-medium text-muted-foreground">
          {title}
        </CardTitle>
      </CardHeader>
      <CardContent>
        <p className="text-2xl font-bold">{value}</p>
      </CardContent>
    </Card>
  )
}