import { useMutation } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useEffect, useState } from "react"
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
import { useLanguage } from "@/i18n/LanguageProvider"

export const Route = createFileRoute("/app/stores/$storeId/ask")({
  component: AskPage,
})

function AskPage() {
  const { storeId } = Route.useParams()
  const { t, language, direction } = useLanguage()
  const [question, setQuestion] = useState(t("ask.defaultQuestion"))
  const [kind, setKind] = useState<"diagnosis" | "creative">("diagnosis")
  const [answer, setAnswer] = useState<AskResponse | null>(null)

  useEffect(() => {
    setQuestion((current) => {
      if (current === "لماذا انخفض الربح هذا الأسبوع؟") return t("ask.defaultQuestion")
      if (current === "Why did profit decline this week?") return t("ask.defaultQuestion")
      return current
    })
  }, [t])

  const mutation = useMutation({
    mutationFn: () => api.ask(storeId, question, kind),
    onSuccess: setAnswer,
  })

  return (
    <div className="space-y-6" dir={direction}>
      <h1 className="text-2xl font-bold">{t("ask.title")}</h1>
      <Card>
        <CardContent className="space-y-4 pt-6">
          <div className="space-y-2">
            <Label>{t("ask.requestType")}</Label>
            <Select value={kind} onValueChange={(value) => setKind(value as "diagnosis" | "creative")}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="diagnosis">{t("ask.diagnosis")}</SelectItem>
                <SelectItem value="creative">{t("ask.creative")}</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label>{t("ask.question")}</Label>
            <Textarea value={question} onChange={(event) => setQuestion(event.target.value)} rows={4} />
          </div>
          <Button onClick={() => mutation.mutate()} disabled={mutation.isPending}>
            {t("common.send")}
          </Button>
        </CardContent>
      </Card>

      {answer && (
        <>
          <Card>
            <CardHeader><CardTitle>{t("ask.recommendation")}</CardTitle></CardHeader>
            <CardContent>{language === "ar" ? answer.recommendation_ar : answer.recommendation_en || "The diagnosis team did not return an English recommendation."}</CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>{t("ask.rankedCauses")}</CardTitle></CardHeader>
            <CardContent className="space-y-2">
              {answer.causes_ranked.map((cause) => (
                <div key={cause.cause_id} className="rounded-md border p-3">
                  <p className="font-medium" dir="ltr">
                    {cause.cause_id} ({Math.round(cause.prob * 100)}%)
                  </p>
                  <p className="text-sm text-muted-foreground">{language === "ar" ? cause.evidence_ar : cause.evidence_en || "No English explanation was returned for this cause."}</p>
                </div>
              ))}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>{t("ask.agentLog")}</CardTitle>
              <p className="text-sm text-muted-foreground">
                {t("ask.tokens")}: {answer.tokens.in} {t("ask.input")} / {answer.tokens.out} {t("ask.output")} · {t("ask.cost")} ${answer.cost_usd.toFixed(4)}
              </p>
            </CardHeader>
            <CardContent className="space-y-3">
              {answer.agent_trace.map((step) => (
                <div key={step.step} className="flex gap-3 border-s-2 border-teal-600 ps-3 text-sm">
                  <h3 dir="ltr">
                    {step.agent} ({language === "ar" ? step.role : ({
                      "منسق": "Coordinator",
                      "محلل": "Analyst",
                      "ناقد": "Critic",
                      "تشخيص": "Diagnosis",
                      "إبداع": "Creative",
                    } as Record<string, string>)[step.role] ?? step.role}) — {t("ask.step")} {step.step}
                  </h3>
                  {language === "ar" ? (
                    <p>{step.content_summary}</p>
                  ) : (
                    <p>Agent execution details are recorded in the trace.</p>
                  )}
                  <p className="text-muted-foreground" dir="ltr">
                    {step.model} · {step.tokens_in}/{step.tokens_out} tok
                    {step.cached ? ` · ${t("ask.cached")}` : ""}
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
