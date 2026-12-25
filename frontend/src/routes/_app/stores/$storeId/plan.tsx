import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { api } from "@/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { formatEGP, formatPct } from "@/lib/format"
import { toast } from "sonner"

export const Route = createFileRoute("/_app/stores/$storeId/plan")({
  component: PlanPage,
})

function PlanPage() {
  const { storeId } = Route.useParams()
  const qc = useQueryClient()

  const { data: plan, isLoading } = useQuery({
    queryKey: ["plan", storeId],
    queryFn: () => api.getPlan(storeId),
  })

  const { data: recs = [] } = useQuery({
    queryKey: ["recommendations", storeId],
    queryFn: () => api.getRecommendations(storeId, "pending"),
  })

  const generate = useMutation({
    mutationFn: () => api.generatePlan(storeId),
    onSuccess: (p) => {
      qc.setQueryData(["plan", storeId], p)
      toast.success("تم توليد الخطة الأسبوعية")
    },
  })

  const approve = useMutation({
    mutationFn: (rid: string) => api.approveRecommendation(rid),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["recommendations", storeId] })
      toast.success("تمت الموافقة")
    },
  })

  const reject = useMutation({
    mutationFn: (rid: string) => api.rejectRecommendation(rid, "مرفوض من الواجهة"),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["recommendations", storeId] })
    },
  })

  const exportCsv = () => {
    window.open(api.exportAdsManagerUrl(storeId), "_blank")
  }

  if (isLoading || !plan) {
    return <p>جاري التحميل…</p>
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">الخطة الأسبوعية</h1>
          <p className="text-sm text-muted-foreground">
            أسبوع {plan.week_start} · محرك {plan.engine}
          </p>
        </div>
        <motionlessActions>
          <Button
            data-testid="generate-plan"
            onClick={() => generate.mutate()}
            disabled={generate.isPending}
          >
            توليد الخطة
          </Button>
          <Button variant="outline" onClick={exportCsv}>
            تصدير Ads Manager
          </Button>
        </motionlessActions>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle>المدقق</CardTitle>
          <Badge variant={plan.validator.passed ? "default" : "destructive"}>
            {plan.validator.passed ? "مقبول" : "مخالفات"}
          </Badge>
        </CardHeader>
        <CardContent>
          {plan.validator.violations.map((v) => (
            <p key={v.code} className="text-destructive text-sm">
              {v.message_ar}
            </p>
          ))}
          {plan.validator.passed && (
            <p className="text-sm text-muted-foreground">
              كل القيود مستوفاة (مخزون، رفض، حد تغيير الميزانية)
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>توزيع الميزانية</CardTitle>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>مجموعة إعلانات</TableHead>
                <TableHead>ميزانية</TableHead>
                <TableHead>تغيير</TableHead>
                <TableHead>السبب</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {plan.allocations.map((a) => (
                <TableRow key={a.ad_set_id}>
                  <TableCell>{a.ad_set_name ?? a.ad_set_id}</TableCell>
                  <TableCell>{formatEGP(a.budget)}</TableCell>
                  <TableCell dir="ltr">{formatPct(a.change_pct)}</TableCell>
                  <TableCell className="max-w-md">{a.reason_ar}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>خصومات مقترحة</CardTitle>
        </CardHeader>
        <CardContent>
          <ul className="list-disc pr-5 space-y-1">
            {plan.discounts.map((d) => (
              <li key={d.product_id}>
                {d.product_name ?? d.product_id} — خصم{" "}
                {formatPct(d.discount)}: {d.reason_ar}
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>متوقع الأسبوع</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3 text-sm">
          <p>ربح: {formatEGP(plan.expected.profit)}</p>
          <p>كاش: {formatEGP(plan.expected.cash_collected)}</p>
          <p>رفض: {formatPct(plan.expected.refusal_rate)}</p>
          <p>نفاد تم تجنبه: {plan.expected.stockouts_avoided}</p>
          <p>صرف: {formatEGP(plan.expected.spend)}</p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>طابور الموافقة</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {recs.length === 0 && (
            <p className="text-muted-foreground">لا توصيات معلّقة</p>
          )}
          {recs.map((r) => (
            <motionlessRec key={r.id} className="border rounded-lg p-3 flex flex-wrap gap-3 justify-between">
              <div>
                <p className="font-medium">{r.title_ar}</p>
                <p className="text-sm text-muted-foreground">{r.detail_ar}</p>
              </div>
              <div className="flex gap-2">
                <Button
                  data-testid={`approve-${r.id}`}
                  size="sm"
                  onClick={() => approve.mutate(r.id)}
                >
                  موافقة
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => reject.mutate(r.id)}
                >
                  رفض
                </Button>
              </div>
            </motionlessRec>
          ))}
        </CardContent>
      </Card>
    </div>
  )
}

function motionlessActions({ children }: { children: React.ReactNode }) {
  return <div className="flex gap-2">{children}</div>
}

function motionlessRec({
  children,
  className,
}: {
  children: React.ReactNode
  className?: string
}) {
  return <div className={className}>{children}</div>
}