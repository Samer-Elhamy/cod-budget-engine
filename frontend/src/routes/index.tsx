import { createFileRoute, Link } from "@tanstack/react-router"
import { useMutation } from "@tanstack/react-query"
import { ArrowLeft, LineChart, Shield, Sparkles, Zap } from "lucide-react"
import { useState } from "react"
import { api } from "@/api"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { formatEGP, whatsappUrl } from "@/lib/format"
import { toast } from "sonner"

export const Route = createFileRoute("/")({
  component: LandingPage,
})

function LandingPage() {
  const wa = whatsappUrl()
  const [track, setTrack] = useState<"tool" | "managed">("tool")
  const [name, setName] = useState("")
  const [phone, setPhone] = useState("")
  const [storeUrl, setStoreUrl] = useState("")

  const leadMutation = useMutation({
    mutationFn: () =>
      api.postLead({ name, phone, store_url: storeUrl, track }),
    onSuccess: () => {
      toast.success("تم استلام طلب الحجز — سنتواصل معك قريبًا")
      setName("")
      setPhone("")
      setStoreUrl("")
    },
    onError: (e: Error) => toast.error(e.message),
  })

  return (
    <div className="min-h-screen bg-gradient-to-b from-slate-50 via-white to-teal-50/40">
      <header className="border-b bg-white/80 backdrop-blur sticky top-0 z-20">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-4">
          <MotionlessLogo />
          <nav className="flex items-center gap-2">
            <Button variant="ghost" asChild>
              <a href={wa} target="_blank" rel="noreferrer">
                واتساب
              </a>
            </Button>
            <Button asChild>
              <Link to="/login">دخول الكونسول</Link>
            </Button>
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-14 space-y-16">
        <section className="grid gap-10 lg:grid-cols-2 items-center">
          <div className="space-y-6">
            <p className="inline-flex items-center gap-2 rounded-full bg-teal-100 px-3 py-1 text-sm text-teal-900">
              <Sparkles className="size-4" />
              محرك قرار أسبوعي لمتاجر ملابس COD
            </p>
            <h1 className="text-4xl font-bold leading-tight text-slate-900 md:text-5xl">
              ميزانية الإعلانات من{" "}
              <span className="text-teal-700">معادلات وبحوث عمليات</span>
              — مش من تخمين الـ LLM
            </h1>
            <p className="text-lg text-slate-600 leading-relaxed">
              نوزّع الصرف على مجموعات الإعلانات والمنتجات مع احترام المخزون
              بالمقاس، رفض الاستلام، والكاش المحصّل. التشخيص والإبداع بالوكلاء
              مع بوابة توفير توكنز على كل استدعاء.
            </p>
            <div className="flex flex-wrap gap-3">
              <Button size="lg" asChild>
                <a href="#demo">احجز عرضًا تجريبيًا</a>
              </Button>
              <Button size="lg" variant="outline" asChild>
                <Link to="/login">جرّب المتجر التجريبي</Link>
              </Button>
            </div>
            <p className="text-sm text-muted-foreground">
              مثال أسبوعي: ربح متوقع {formatEGP(16_400)} بعد تطبيق القيود
            </p>
          </div>
          <Card className="border-teal-200 shadow-lg shadow-teal-900/5">
            <CardHeader>
              <CardTitle>مساران، محرك واحد</CardTitle>
              <CardDescription>نفس الكونسول — اختلاف التنفيذ</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-2">
              <TrackCard
                title="أداة للميديا باير والوكالات"
                desc="توصيات + تصدير لـ Ads Manager — أنت تنفّذ"
                active={track === "tool"}
                onClick={() => setTrack("tool")}
              />
              <TrackCard
                title="خدمة مُدارة"
                desc="ننفّذ بعد موافقتك — عقد وحدود مسؤولية واضحة"
                active={track === "managed"}
                onClick={() => setTrack("managed")}
              />
            </CardContent>
          </Card>
        </section>

        <section className="space-y-6">
          <h2 className="text-2xl font-bold">كيف يعمل؟</h2>
          <div className="grid gap-4 md:grid-cols-3">
            <Step
              icon={LineChart}
              title="OR أسبوعيًا"
              text="MILP + MPC + مدقق — الأرقام دائمًا من الكود"
            />
            <Step
              icon={Zap}
              title="وكلاء عند الحاجة"
              text="تشخيص ربح، زوايا إبداعية، ورسائل العملاء — مع سجل تكلفة"
            />
            <Step
              icon={Shield}
              title="رفع بدون Meta API"
              text="CSV وتقارير — فحص عربي وتقرير أخطاء صفّصف"
            />
          </div>
        </section>

        <section id="demo" className="grid gap-8 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>حجز عرض تجريبي</CardTitle>
              <CardDescription>
                المسار المختار: {track === "tool" ? "أداة" : "خدمة مُدارة"}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <LeadField label="الاسم" value={name} onChange={setName} />
              <LeadField
                label="الهاتف"
                value={phone}
                onChange={setPhone}
                placeholder="01xxxxxxxxx"
              />
              <LeadField
                label="رابط المتجر"
                value={storeUrl}
                onChange={setStoreUrl}
                placeholder="https://"
              />
              <Button
                className="w-full"
                disabled={leadMutation.isPending}
                onClick={() => leadMutation.mutate()}
              >
                إرسال الطلب
              </Button>
            </CardContent>
          </Card>
          <Card className="bg-slate-900 text-slate-50 border-0">
            <CardHeader>
              <CardTitle>محادثة سريعة</CardTitle>
              <CardDescription className="text-slate-300">
                للأسئلة التجارية والفنيّة
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="text-slate-200 leading-relaxed">
                اسأل عن التسعير، التكامل مع EasyOrders/WooCommerce، أو سياسة
                البيانات وفق قانون حماية البيانات المصري.
              </p>
              <Button variant="secondary" asChild className="w-full">
                <a href={wa} target="_blank" rel="noreferrer">
                  <ArrowLeft className="size-4 ml-2" />
                  فتح واتساب
                </a>
              </Button>
            </CardContent>
          </Card>
        </section>
      </main>

      <footer className="border-t py-8 text-center text-sm text-muted-foreground">
        محرك ميزانية COD — الأرقام من الكود · {new Date().getFullYear()}
      </footer>
    </div>
  )
}

function MotionlessLogo() {
  return (
    <div className="font-bold text-teal-800 text-lg">محرك ميزانية COD</div>
  )
}

function TrackCard({
  title,
  desc,
  active,
  onClick,
}: {
  title: string
  desc: string
  active: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`rounded-xl border p-4 text-right transition ${
        active
          ? "border-teal-600 bg-teal-50 ring-2 ring-teal-600/30"
          : "border-border hover:bg-muted/50"
      }`}
    >
      <p className="font-semibold">{title}</p>
      <p className="text-sm text-muted-foreground mt-1">{desc}</p>
    </button>
  )
}

function Step({
  icon: Icon,
  title,
  text,
}: {
  icon: typeof LineChart
  title: string
  text: string
}) {
  return (
    <Card>
      <CardHeader>
        <Icon className="size-8 text-teal-700 mb-2" />
        <CardTitle className="text-lg">{title}</CardTitle>
      </CardHeader>
      <CardContent>
        <p className="text-muted-foreground">{text}</p>
      </CardContent>
    </Card>
  )
}

function LeadField({
  label,
  value,
  onChange,
  placeholder,
}: {
  label: string
  value: string
  onChange: (v: string) => void
  placeholder?: string
}) {
  return (
    <div className="space-y-2">
      <Label>{label}</Label>
      <Input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        dir="ltr"
        className="text-left"
      />
    </div>
  )
}