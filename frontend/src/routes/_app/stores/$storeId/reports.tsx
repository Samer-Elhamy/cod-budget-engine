import { createFileRoute } from "@tanstack/react-router"
import { useState } from "react"
import { api } from "@/api"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"

export const Route = createFileRoute("/_app/stores/$storeId/reports")({
  component: ReportsPage,
})

function ReportsPage() {
  const { storeId } = Route.useParams()
  const [month, setMonth] = useState("2025-12")
  const htmlUrl = api.monthlyReportUrl(storeId, month, "html")
  const pdfUrl = api.monthlyReportUrl(storeId, month, "pdf")

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">التقرير الشهري</h1>
      <Card>
        <CardHeader>
          <CardTitle>اختر الشهر</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4 max-w-sm">
          <div className="space-y-2">
            <Label>الشهر (YYYY-MM)</Label>
            <Input
              value={month}
              onChange={(e) => setMonth(e.target.value)}
              dir="ltr"
            />
          </div>
          <MotionlessBtns>
            <Button asChild variant="outline">
              <a href={htmlUrl} target="_blank" rel="noreferrer">
                عرض HTML
              </a>
            </Button>
            <Button asChild>
              <a href={pdfUrl} download>
                تنزيل PDF
              </a>
            </Button>
          </MotionlessBtns>
        </CardContent>
      </Card>
    </div>
  )
}

function MotionlessBtns({ children }: { children: React.ReactNode }) {
  return <div className="flex gap-2">{children}</div>
}