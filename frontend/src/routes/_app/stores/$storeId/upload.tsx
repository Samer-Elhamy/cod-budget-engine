import { useMutation } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { useState } from "react"
import { api, type UploadKind, type UploadResult } from "@/api"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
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
import { toast } from "sonner"

const KINDS: { id: UploadKind; label: string }[] = [
  { id: "orders", label: "طلبات" },
  { id: "inventory", label: "مخزون" },
  { id: "ad_spend", label: "صرف إعلانات" },
  { id: "shipments", label: "شحنات" },
  { id: "meta_report", label: "تقرير ميتا" },
  { id: "tiktok_report", label: "تقرير تيك توك" },
]

const TEMPLATES: Record<UploadKind, string> = {
  orders: "order_id,sku,size,qty,phone,status\n",
  inventory: "sku,product_name,size,qty\n",
  ad_spend: "date,ad_set_id,spend,impressions,clicks\n",
  shipments: "tracking,status,order_id,fee\n",
  meta_report: "campaign,ad_set,spend,results\n",
  tiktok_report: "campaign,ad_group,spend,conversions\n",
}

export const Route = createFileRoute("/_app/stores/$storeId/upload")({
  component: UploadPage,
})

function UploadPage() {
  const { storeId } = Route.useParams()
  const [kind, setKind] = useState<UploadKind>("orders")
  const [file, setFile] = useState<File | null>(null)
  const [result, setResult] = useState<UploadResult | null>(null)

  const mutation = useMutation({
    mutationFn: () => {
      if (!file) throw new Error("اختر ملفًا")
      return api.uploadCsv(storeId, kind, file)
    },
    onSuccess: (res) => {
      setResult(res)
      toast[res.ok ? "success" : "error"](
        res.ok ? `تم استيراد ${res.rows} صفًا` : "فشل التحقق من الملف",
      )
    },
    onError: (e: Error) => toast.error(e.message),
  })

  const downloadTemplate = () => {
    const blob = new Blob([TEMPLATES[kind]], { type: "text/csv;charset=utf-8" })
    const a = document.createElement("a")
    a.href = URL.createObjectURL(blob)
    a.download = `template-${kind}.csv`
    a.click()
    URL.revokeObjectURL(a.href)
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold">رفع البيانات</h1>
      <Card>
        <CardHeader>
          <CardTitle>ملف CSV</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <Select value={kind} onValueChange={(v) => setKind(v as UploadKind)}>
            <SelectTrigger data-testid="upload-kind">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {KINDS.map((k) => (
                <SelectItem key={k.id} value={k.id}>
                  {k.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <motionlessRow>
            <Button type="button" variant="outline" onClick={downloadTemplate}>
              تنزيل قالب
            </Button>
            <input
              data-testid="csv-file"
              type="file"
              accept=".csv"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
            <Button
              data-testid="upload-submit"
              disabled={!file || mutation.isPending}
              onClick={() => mutation.mutate()}
            >
              رفع وتحقق
            </Button>
          </motionlessRow>
        </CardContent>
      </Card>

      {result && (
        <Card>
          <CardHeader>
            <CardTitle>
              تقرير التحقق — {result.ok ? "ناجح" : "أخطاء"}
            </CardTitle>
          </CardHeader>
          <CardContent>
            {result.errors.length === 0 ? (
              <p className="text-emerald-700">لا أخطاء</p>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>صف</TableHead>
                    <TableHead>عمود</TableHead>
                    <TableHead>الرسالة</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {result.errors.map((err, i) => (
                    <TableRow key={i}>
                      <TableCell>{err.row}</TableCell>
                      <TableCell dir="ltr">{err.column}</TableCell>
                      <TableCell>{err.message_ar}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}

function motionlessRow({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-3">{children}</div>
  )
}