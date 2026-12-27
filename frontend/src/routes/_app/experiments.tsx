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

export const Route = createFileRoute("/_app/experiments")({
  component: ExperimentsPage,
})

function ExperimentsPage() {
  const { data, refetch } = useQuery({
    queryKey: ["experiments"],
    queryFn: () => api.getExperiments(),
    refetchInterval: 30_000,
  })

  useEffect(() => {
    const id = setInterval(() => refetch(), 30_000)
    return () => clearInterval(id)
  }, [refetch])

  if (!data) return <p>جاري التحميل…</p>

  return (
    <div className="space-y-6">
      <div className="flex justify-between items-center">
        <h1 className="text-2xl font-bold">التجارب A / A2 / B</h1>
        <p className="text-xs text-muted-foreground">
          آخر تحديث: {new Date(data.updated_at).toLocaleString("ar-EG")}
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>جدول H1–H4</CardTitle>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>الفرضية</TableHead>
                <TableHead>النتيجة</TableHead>
                <TableHead>الفائز</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.hypotheses.map((h) => (
                <TableRow key={h.id}>
                  <TableCell>
                    {h.id}: {h.name}
                  </TableCell>
                  <TableCell>{h.result_ar}</TableCell>
                  <TableCell dir="ltr">{h.winner ?? "—"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <MotionlessGrid>
        <Card>
          <CardHeader>
            <CardTitle>منحنى باريتو</CardTitle>
          </CardHeader>
          <CardContent>
            <img
              src={data.pareto_image_url}
              alt="Pareto"
              className="w-full rounded-md border"
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>تصميم factorial</CardTitle>
          </CardHeader>
          <CardContent>
            <img
              src={data.factorial_image_url}
              alt="Factorial"
              className="w-full rounded-md border"
            />
          </CardContent>
        </Card>
      </MotionlessGrid>
    </div>
  )
}

function MotionlessGrid({ children }: { children: React.ReactNode }) {
  return <div className="grid gap-4 lg:grid-cols-2">{children}</div>
}