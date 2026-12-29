import { createFileRoute } from "@tanstack/react-router"
import { useState } from "react"
import { api } from "@/api"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { useLanguage } from "@/i18n/LanguageProvider"

export const Route = createFileRoute("/app/stores/$storeId/reports")({
  component: ReportsPage,
})

function ReportsPage() {
  const { storeId } = Route.useParams()
  const { t, language, direction } = useLanguage()
  const [month, setMonth] = useState("2026-12")
  const htmlUrl = api.monthlyReportUrl(storeId, month, "html", language)
  const pdfUrl = api.monthlyReportUrl(storeId, month, "pdf", language)

  return (
    <div className="space-y-6" dir={direction}>
      <h1 className="text-2xl font-bold">{t("reports.title")}</h1>
      <Card>
        <CardHeader><CardTitle>{t("reports.chooseMonth")}</CardTitle></CardHeader>
        <CardContent className="max-w-sm space-y-4">
          <div className="space-y-2">
            <Label>{t("reports.monthFormat")}</Label>
            <Input value={month} onChange={(event) => setMonth(event.target.value)} dir="ltr" />
          </div>
          <div className="flex flex-wrap gap-2">
            <Button asChild variant="outline">
              <a href={htmlUrl} target="_blank" rel="noreferrer">{t("reports.viewHtml")}</a>
            </Button>
            <Button asChild><a href={pdfUrl} download>{t("reports.downloadPdf")}</a></Button>
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
