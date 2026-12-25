import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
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
import { useState } from "react"
import { toast } from "sonner"

export const Route = createFileRoute("/_app/system")({
  component: SystemPage,
})

function SystemPage() {
  const qc = useQueryClient()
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
    mutationFn: (f: AdminFlags) => api.putAdminFlags(f),
    onSuccess: (f) => {
      qc.setQueryData(["admin-flags"], f)
      toast.success("تم حفظ الأعلام")
    },
  })

  const current = draft ?? flags

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">حالة النظام</h1>
      <Card>
        <CardHeader>
          <CardTitle>المكوّنات</CardTitle>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>المكوّن</TableHead>
                <TableHead>الحالة</TableHead>
                <TableHead>إصدار</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {status.map((c) => (
                <TableRow key={c.component}>
                  <TableCell>{c.component}</TableCell>
                  <TableCell>
                    <Badge variant={c.status === "real" ? "default" : "secondary"}>
                      {c.status === "real" ? "حقيقي" : "stub"}
                    </Badge>
                  </TableCell>
                  <TableCell dir="ltr">{c.version ?? "—"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      {current && (
        <Card>
          <CardHeader>
            <CardTitle>أعلام الأدمن</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4 max-w-md">
            <motionlessField label="ENGINE">
              <Select
                value={current.ENGINE}
                onValueChange={(v) =>
                  setDraft({
                    ...current,
                    ENGINE: v as AdminFlags["ENGINE"],
                  })
                }
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="a2">A2</SelectItem>
                  <SelectItem value="milp">MILP</SelectItem>
                </SelectContent>
              </Select>
            </motionlessField>
            <motionlessField label="TEAM">
              <Select
                value={current.TEAM}
                onValueChange={(v) =>
                  setDraft({ ...current, TEAM: v as AdminFlags["TEAM"] })
                }
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="d0">D0</SelectItem>
                  <SelectItem value="s">S</SelectItem>
                  <SelectItem value="s_plus">S+</SelectItem>
                </SelectContent>
              </Select>
            </motionlessField>
            <Button onClick={() => save.mutate(current)}>حفظ</Button>
          </CardContent>
        </Card>
      )}
    </div>
  )
}

function motionlessField({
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