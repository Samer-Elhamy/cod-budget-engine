import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { api } from "@/api"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { useLanguage } from "@/i18n/LanguageProvider"
import { formatDate } from "@/lib/format"

export const Route = createFileRoute("/app/stores/$storeId/changelog")({
  component: ChangelogPage,
})

function ChangelogPage() {
  const { storeId } = Route.useParams()
  const { t, language, direction } = useLanguage()
  const { data = [] } = useQuery({
    queryKey: ["changelog", storeId],
    queryFn: () => api.getChangelog(storeId),
  })

  return (
    <div className="space-y-6" dir={direction}>
      <h1 className="text-2xl font-bold">{t("changelog.title")}</h1>
      {data.length === 0 ? (
        <p className="text-muted-foreground">{t("common.unavailable")}</p>
      ) : (
        <ul className="space-y-3">
          {data.map((entry) => (
            <Card key={entry.id}>
              <CardHeader className="pb-2">
                <CardTitle className="text-base">{language === "ar" ? entry.action_ar : entry.action_en || "Store activity recorded"}</CardTitle>
                <p className="text-xs text-muted-foreground">
                  {formatDate(entry.at, language)} · <span dir="ltr">{entry.actor}</span>
                </p>
              </CardHeader>
              <CardContent><p className="text-sm">{language === "ar" ? entry.payload_summary_ar : entry.payload_summary_en || "No additional details are available in English."}</p></CardContent>
            </Card>
          ))}
        </ul>
      )}
    </div>
  )
}
