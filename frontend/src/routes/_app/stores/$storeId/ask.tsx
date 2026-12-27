import { useMutation } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useState } from "react"
import { api, type AskResponse } from "@/api"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"

export const Route = createFileRoute("/_app/stores/$storeId/ask")({
  component: AskPage,
})

function AskPage() {
  const { storeId } = Route.useParams()
  const [question, setQuestion] = useState("لماذا انخفض الربح هذا الأسبوع؟")
  const [kind, setKind] = useState<"diagnosis" | "creative">("diagnosis")
  const [answer, setAnswer] = useState<AskResponse | null>(null)

  const mutation = useMutation({
    mutationFn: () => api.ask(storeId, question, kind),
    onSuccess: setAnswer,
  })

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">اسأل الفريق</h1>
      <Card>
        <CardContent className="pt-6 space-y-4">
          <MotionlessField label="نوع الطلب">
            <Select
              value={kind}
              onValueChange={(v) => setKind(v as "diagnosis" | "creative")}
            >
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="diagnosis">تشخيص</SelectItem>
                <SelectItem value="creative">إبداع</SelectItem>
              </SelectContent>
            </Select>
          </MotionlessField>
          <MotionlessField label="سؤالك">
            <Textarea value={question} onChange={(e) => setQuestion(e.target.value)} rows={4} />
          </MotionlessField>
          <Button onClick={() => mutation.mutate()} disabled={mutation.isPending}>
            إرسال
          </Button>
        </CardContent>
      </Card>

      {answer && (
        <>
          <Card>
            <CardHeader>
              <CardTitle>التوصية</CardTitle>
            </CardHeader>
            <CardContent>{answer.recommendation_ar}</CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>أسباب مرتّبة</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {answer.causes_ranked.map((c) => (
                <div key={c.cause_id} className="border rounded-md p-3">
                  <p className="font-medium">
                    {c.cause_id} ({Math.round(c.prob * 100)}%)
                  </p>
                  <p className="text-sm text-muted-foreground">{c.evidence_ar}</p>
                </div>
              ))}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>سجل الوكلاء</CardTitle>
              <p className="text-sm text-muted-foreground">
                توكنز: {answer.tokens.in} داخل / {answer.tokens.out} خارج · تكلفة{" "}
                ${answer.cost_usd.toFixed(4)}
              </p>
            </CardHeader>
            <CardContent className="space-y-3">
              {answer.agent_trace.map((s) => (
                <div key={s.step} className="flex gap-3 text-sm border-r-2 border-teal-600 pr-3">
                  <h3>
                    {s.agent} ({s.role}) — خطوة {s.step}
                  </h3>
                  <p>{s.content_summary}</p>
                  <p className="text-muted-foreground">
                    {s.model} · {s.tokens_in}/{s.tokens_out} tok
                    {s.cached ? " · مخبأ" : ""}
                  </p>
                </div>
              ))}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}

function MotionlessField({
  label,
  children,
}: {
  label: string
  children: React.ReactNode
}) {
  return (
    <div className="space-y-2">
      <Label>{label}</Label>
      {children}
    </div>
  )
}