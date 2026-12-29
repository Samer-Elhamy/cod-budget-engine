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
import { useLanguage } from "@/i18n/LanguageProvider"
import { toast } from "sonner"

const TEMPLATES: Record<UploadKind, string> = {
  orders: "order_id,order_date,product_id,size,quantity,total,cash_collected,ad_set_id,utm_campaign,status,line_total\n",
  inventory: "product_id,size,quantity\n",
  ad_spend: "date,ad_set_id,spend,impressions,clicks,campaign_id,content_ids\n",
  shipments: "shipment_id,order_id,status,delivered_at\n",
  products: "product_id,product_name,category,price,unit_cost,ship_cost,refusal_cost,cod_fee_rate,core_sizes,stale_value,discount_options\n",
  google_ads: "date,ad_set_id,spend,impressions,clicks,campaign_id,content_ids\n",
  meta_report: "date,ad_set_id,spend,impressions,clicks,campaign_id,content_ids\n",
  tiktok_report: "date,ad_set_id,spend,impressions,clicks,campaign_id,content_ids\n",
}

export const Route = createFileRoute("/app/stores/$storeId/upload")({
  component: UploadPage,
})

function UploadPage() {
  const { storeId } = Route.useParams()
  const { t, language, direction } = useLanguage()
  const [kind, setKind] = useState<UploadKind>("orders")
  const [file, setFile] = useState<File | null>(null)
  const [result, setResult] = useState<UploadResult | null>(null)
  const kinds: { id: UploadKind; label: string }[] = [
    { id: "orders", label: t("upload.orders") },
    { id: "inventory", label: t("upload.inventory") },
    { id: "ad_spend", label: t("upload.adSpend") },
    { id: "shipments", label: t("upload.shipments") },
    { id: "products", label: t("upload.products") },
    { id: "google_ads", label: t("upload.google") },
    { id: "meta_report", label: t("upload.meta") },
    { id: "tiktok_report", label: t("upload.tiktok") },
  ]

  const mutation = useMutation({
    mutationFn: () => {
      if (!file) throw new Error(t("upload.pickFile"))
      return api.uploadCsv(storeId, kind, file)
    },
    onSuccess: (response) => {
      setResult(response)
      toast[response.ok ? "success" : "error"](
        response.ok
          ? t("upload.importedRows", { count: response.rows })
          : t("upload.validationFailed"),
      )
    },
    onError: (error: Error) => toast.error(error.message),
  })

  const downloadTemplate = () => {
    const blob = new Blob([TEMPLATES[kind]], { type: "text/csv;charset=utf-8" })
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement("a")
    anchor.href = url
    anchor.download = `template-${kind}.csv`
    anchor.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-6" dir={direction}>
      <h1 className="text-2xl font-bold">{t("upload.title")}</h1>
      <Card>
        <CardHeader><CardTitle>{t("upload.csvFile")}</CardTitle></CardHeader>
        <CardContent className="space-y-4">
          <Select value={kind} onValueChange={(value) => setKind(value as UploadKind)}>
            <SelectTrigger data-testid="upload-kind"><SelectValue /></SelectTrigger>
            <SelectContent>
              {kinds.map((item) => (
                <SelectItem key={item.id} value={item.id}>{item.label}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <div className="flex flex-wrap items-center gap-3">
            <Button type="button" variant="outline" onClick={downloadTemplate}>{t("upload.downloadTemplate")}</Button>
            <input data-testid="csv-file" type="file" accept=".csv" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
            <Button data-testid="upload-submit" disabled={!file || mutation.isPending} onClick={() => mutation.mutate()}>
              {t("upload.submit")}
            </Button>
          </div>
        </CardContent>
      </Card>

      {result && (
        <Card>
          <CardHeader>
            <CardTitle>{t("upload.validationReport")} — {result.ok ? t("common.success") : t("common.errors")}</CardTitle>
          </CardHeader>
          <CardContent>
            {result.errors.length === 0 ? (
              <p className="text-emerald-700">{t("common.noErrors")}</p>
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t("common.row")}</TableHead>
                    <TableHead>{t("common.column")}</TableHead>
                    <TableHead>{t("common.message")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {result.errors.map((error, index) => (
                    <TableRow key={index}>
                      <TableCell>{error.row}</TableCell>
                      <TableCell dir="ltr">{error.column}</TableCell>
                      <TableCell>{language === "ar" ? error.message_ar : error.message_en || "The uploaded data did not pass validation."}</TableCell>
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
