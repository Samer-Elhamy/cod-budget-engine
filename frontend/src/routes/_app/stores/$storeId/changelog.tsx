import { useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { api } from "@/api"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"

export const Route = createFileRoute("/_app/stores/$storeId/changelog")({
  component: ChangelogPage,
})

function ChangelogPage() {
  const { storeId } = Route.useParams()
  const { data = [] } = useQuery({
    queryKey: ["changelog", storeId],
    queryFn: () => api.getChangelog(storeId),
  })

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">سجل التغييرات</h1>
      <ul className="space-y-3">
        {data.map((e) => (
          <Card key={e.id}>
            <CardHeader className="pb-2">
              <CardTitle className="text-base">{e.action_ar}</CardTitle>
              <p className="text-xs text-muted-foreground">
                {new Date(e.at).toLocaleString("ar-EG")} · {e.actor}
              </p>
            </CardHeader>
            <CardContent>
              <p className="text-sm">{e.payload_summary_ar}</p>
            </CardContent>
          </Card>
        ))}
      </ul>
    </div>
  )
}