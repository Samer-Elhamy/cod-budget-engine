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
import { useLanguage } from "@/i18n/LanguageProvider"
import { formatEGP, formatPct } from "@/lib/format"
import { toast } from "sonner"

export const Route = createFileRoute("/app/stores/$storeId/plan")({
  component: PlanPage,
})

function PlanPage() {
  const { storeId } = Route.useParams()
  const { t, language, direction } = useLanguage()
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
    onSuccess: (result) => {
      qc.setQueryData(["plan", storeId], result)
      toast.success(t("plan.generated"))
    },
  })
  const approve = useMutation({
    mutationFn: (rid: string) => api.approveRecommendation(rid),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["recommendations", storeId] })
      toast.success(t("plan.approved"))
    },
  })
  const reject = useMutation({
    mutationFn: (rid: string) => api.rejectRecommendation(rid, t("plan.rejectedNote")),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["recommendations", storeId] }),
  })
  const exportCsv = async () => {
    try {
      const blob = await api.downloadAdsManagerCsv(storeId)
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement("a")
      anchor.href = url
      anchor.download = "ads-manager-bulk.csv"
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not download the CSV export.")
    }
  }

  if (isLoading || !plan) return <p>{t("common.loading")}</p>

  return (
    <div className="space-y-6" dir={direction}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">{t("plan.title")}</h1>
          <p className="text-sm text-muted-foreground">
            {t("plan.week")} {plan.week_start} · {t("plan.engine")} {plan.engine}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button data-testid="generate-plan" onClick={() => generate.mutate()} disabled={generate.isPending}>
            {t("plan.generate")}
          </Button>
          <Button variant="outline" onClick={exportCsv}>{t("plan.export")}</Button>
        </div>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle>{t("plan.validator")}</CardTitle>
          <Badge variant={plan.validator.passed ? "default" : "destructive"}>
            {plan.validator.passed ? t("plan.accepted") : t("plan.violations")}
          </Badge>
        </CardHeader>
        <CardContent>
          {plan.validator.violations.map((violation) => (
            <p key={violation.code} className="text-sm text-destructive">{language === "ar" ? violation.message_ar : violation.message_en || "The plan failed a constraint validation check."}</p>
          ))}
          {plan.validator.passed && (
            <p className="text-sm text-muted-foreground">{t("plan.allConstraintsMet")}</p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>{t("plan.allocation")}</CardTitle></CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("plan.adSet")}</TableHead>
                <TableHead>{t("plan.budget")}</TableHead>
                <TableHead>{t("plan.change")}</TableHead>
                <TableHead>{t("plan.reason")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {plan.allocations.map((allocation) => (
                <TableRow key={allocation.ad_set_id}>
                  <TableCell>{allocation.ad_set_name ?? allocation.ad_set_id}</TableCell>
                  <TableCell>{formatEGP(allocation.budget, language)}</TableCell>
                  <TableCell dir="ltr">{formatPct(allocation.change_pct, language)}</TableCell>
                  <TableCell className="max-w-md">{language === "ar" ? allocation.reason_ar : allocation.reason_en || "No English explanation is available for this allocation."}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>{t("plan.discounts")}</CardTitle></CardHeader>
        <CardContent>
          <ul className="list-disc ps-5 space-y-1">
            {plan.discounts.map((discount) => (
              <li key={discount.product_id}>
                {discount.product_name ?? discount.product_id} — {t("plan.discount")} {formatPct(discount.discount, language)} : {language === "ar" ? discount.reason_ar : discount.reason_en || "No English explanation is available for this discount."}
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>{t("plan.expected")}</CardTitle></CardHeader>
        <CardContent className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
          <p>{t("plan.profit")}: {formatEGP(plan.expected.profit, language)}</p>
          <p>{t("plan.cash")}: {formatEGP(plan.expected.cash_collected, language)}</p>
          <p>{t("plan.refusal")}: {formatPct(plan.expected.refusal_rate, language)}</p>
          <p>{t("plan.stockoutsAvoided")}: {plan.expected.stockouts_avoided}</p>
          <p>{t("plan.spend")}: {formatEGP(plan.expected.spend, language)}</p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>{t("plan.approvalQueue")}</CardTitle></CardHeader>
        <CardContent className="space-y-3">
          {recs.length === 0 && <p className="text-muted-foreground">{t("plan.noPending")}</p>}
          {recs.map((recommendation) => (
            <div key={recommendation.id} className="flex flex-wrap justify-between gap-3 rounded-lg border p-3">
              <div>
                <p className="font-medium">{language === "ar" ? recommendation.title_ar : recommendation.title_en || recommendation.title_ar}</p>
                <p className="text-sm text-muted-foreground">{language === "ar" ? recommendation.detail_ar : recommendation.detail_en || "No English explanation is available for this recommendation."}</p>
              </div>
              <div className="flex gap-2">
                <Button data-testid={`approve-${recommendation.id}`} size="sm" onClick={() => approve.mutate(recommendation.id)}>
                  {t("plan.approve")}
                </Button>
                <Button size="sm" variant="outline" onClick={() => reject.mutate(recommendation.id)}>
                  {t("plan.reject")}
                </Button>
              </div>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  )
}
