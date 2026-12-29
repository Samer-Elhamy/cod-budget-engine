import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useState } from "react"
import { toast } from "sonner"
import { api, type AdminFlags } from "@/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { useLanguage } from "@/i18n/LanguageProvider"

export const Route = createFileRoute("/app/system")({
  component: SystemPage,
})

function SystemPage() {
  const { t, direction } = useLanguage()
  const queryClient = useQueryClient()
  const { data: status = [] } = useQuery({
    queryKey: ["system-status"],
    queryFn: () => api.getSystemStatus(),
  })
  const { data: flags } = useQuery({
    queryKey: ["admin-flags"],
    queryFn: () => api.getAdminFlags(),
  })
  const [draft, setDraft] = useState<AdminFlags | null>(null)

  const save = useMutation({
    mutationFn: (value: AdminFlags) => api.putAdminFlags(value),
    onSuccess: (value) => {
      queryClient.setQueryData(["admin-flags"], value)
      toast.success(t("system.saved"))
    },
  })

  const current = draft ?? flags

  return (
    <div className="space-y-6" dir={direction}>
      <h1 className="text-2xl font-bold">{t("system.title")}</h1>
      <Card>
        <CardHeader><CardTitle>{t("system.components")}</CardTitle></CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("common.component")}</TableHead>
                <TableHead>{t("common.status")}</TableHead>
                <TableHead>{t("common.version")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {status.map((component) => (
                <TableRow key={component.component}>
                  <TableCell dir="ltr">{component.component}</TableCell>
                  <TableCell>
                    <Badge variant={component.status === "real" ? "default" : "secondary"}>
                      {component.status === "real" ? t("common.real") : t("system.stub")}
                    </Badge>
                  </TableCell>
                  <TableCell dir="ltr">{component.version ?? "—"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {current && (
        <Card>
          <CardHeader><CardTitle>{t("system.adminFlags")}</CardTitle></CardHeader>
          <CardContent className="grid max-w-md gap-4">
            <div className="space-y-2">
              <Label>{t("system.engine")}</Label>
              <Select value={current.ENGINE} onValueChange={(value) => setDraft({ ...current, ENGINE: value as AdminFlags["ENGINE"] })}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="a2">A2</SelectItem>
                  <SelectItem value="milp">MILP</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label>{t("system.team")}</Label>
              <Select value={current.TEAM} onValueChange={(value) => setDraft({ ...current, TEAM: value as AdminFlags["TEAM"] })}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="d0">D0</SelectItem>
                  <SelectItem value="s">S</SelectItem>
                  <SelectItem value="s_plus">S+</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <Button onClick={() => save.mutate(current)} disabled={save.isPending}>{t("common.save")}</Button>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
