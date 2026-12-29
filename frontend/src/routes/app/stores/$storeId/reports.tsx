import { createFileRoute } from "@tanstack/react-router"
import { useState } from "react"
import { api } from "@/api"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { useLanguage } from "@/i18n/LanguageProvider"
import { toast } from "sonner"

export const Route = createFileRoute("/app/stores/$storeId/reports")({
  component: ReportsPage,
})

function ReportsPage() {
  const { storeId } = Route.useParams()
  const { t, language, direction } = useLanguage()
  const [month, setMonth] = useState("2026-12")
  const [busy, setBusy] = useState<"html" | "pdf" | null>(null)

  const viewHtml = async () => {
    const tab = window.open("about:blank", "_blank")
    if (!tab) {
      toast.error("Allow pop-ups to view the HTML report.")
      return
    }
    setBusy("html")
    try {
      const blob = await api.downloadMonthlyReport(storeId, month, "html", language)
      const url = URL.createObjectURL(blob)
      tab.location.href = url
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (error) {
      tab.close()
      toast.error(error instanceof Error ? error.message : "Could not open the monthly report.")
    } finally {
      setBusy(null)
    }
  }

  const downloadPdf = async () => {
    setBusy("pdf")
    try {
      const blob = await api.downloadMonthlyReport(storeId, month, "pdf", language)
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement("a")
      anchor.href = url
      anchor.download = `monthly-report-${month}.pdf`
      document.body.appendChild(anchor)
      anchor.click()
      anchor.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not download the PDF report.")
    } finally {
      setBusy(null)
    }
  }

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
            <Button variant="outline" onClick={viewHtml} disabled={busy !== null}>
              {t("reports.viewHtml")}
            </Button>
            <Button onClick={downloadPdf} disabled={busy !== null}>
              {t("reports.downloadPdf")}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
