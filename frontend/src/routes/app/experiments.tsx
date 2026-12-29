import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useEffect } from "react"
import { api } from "@/api"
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

const EXPERIMENTS_EN: Record<string, { name: string; result: string }> = {\n  H1: { name: "MILP outperforms equal allocation", result: "Profit improved by 7.2%." },\n  H2: { name: "A2 vs. MILP without additional demand", result: "MILP performed better by a 0.06 margin." },\n  H3: { name: "MILP non-inferiority (M=0.05)", result: "Statistical non-inferiority was established." },\n  H4: { name: "S+ vs. D0 diagnosis team", result: "Causal diagnosis quality improved at a higher cost." },\n}

export const Route = createFileRoute("/app/experiments")({
  component: ExperimentsPage,
})

function ExperimentsPage() {
  const { t, language, direction } = useLanguage()
  const { data, refetch } = useQuery({
    queryKey: ["experiments"],
    queryFn: () => api.getExperiments(),
    refetchInterval: 30_000,
  })

  useEffect(() => {
    const id = setInterval(() => refetch(), 30_000)
    return () => clearInterval(id)
  }, [refetch])

  if (!data) return <p>{t("common.loading")}</p>

  return (
    <div className="space-y-6" dir={direction}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">{t("experiments.title")}</h1>
        <p className="text-xs text-muted-foreground">
          {t("experiments.lastUpdated")}: {new Date(data.updated_at).toLocaleString(language === "ar" ? "ar-EG" : "en-EG")}
        </p>
      </div>

      <Card>
        <CardHeader><CardTitle>{t("experiments.table")}</CardTitle></CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("experiments.hypothesis")}</TableHead>
                <TableHead>{t("experiments.result")}</TableHead>
                <TableHead>{t("experiments.winner")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.hypotheses.map((hypothesis) => (
                <TableRow key={hypothesis.id}>
                  <TableCell><span dir="ltr">{hypothesis.id}</span>: {language === "ar" ? hypothesis.name : (EXPERIMENTS_EN[hypothesis.id]?.name ?? hypothesis.name)}</TableCell>
                  <TableCell>{language === "ar" ? hypothesis.result_ar : (EXPERIMENTS_EN[hypothesis.id]?.result ?? "No English summary is available.")}</TableCell>
                  <TableCell dir="ltr">{hypothesis.winner ?? "—"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>{t("experiments.pareto")}</CardTitle></CardHeader>
          <CardContent>
            <img src={data.pareto_image_url} alt={t("experiments.pareto")} className="w-full rounded-md border" />
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>{t("experiments.factorial")}</CardTitle></CardHeader>
          <CardContent>
            <img src={data.factorial_image_url} alt={t("experiments.factorial")} className="w-full rounded-md border" />
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
