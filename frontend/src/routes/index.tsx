import { useMutation } from "@tanstack/react-query"
import { createFileRoute, Link } from "@tanstack/react-router"
import { ArrowLeft, LineChart, Shield, Sparkles, Zap } from "lucide-react"
import { useState } from "react"
import { api } from "@/api"
import { LanguageSwitcher } from "@/components/Common/LanguageSwitcher"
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
import { useLanguage } from "@/i18n/LanguageProvider"
import { formatEGP } from "@/lib/format"
import { whatsappUrl } from "@/lib/format"
import { toast } from "sonner"

export const Route = createFileRoute("/")({
  component: LandingPage,
})

function LandingPage() {
  const { t, language, direction } = useLanguage()
  const wa = whatsappUrl()
  const [track, setTrack] = useState<"tool" | "managed">("tool")
  const [name, setName] = useState("")
  const [phone, setPhone] = useState("")
  const [storeUrl, setStoreUrl] = useState("")

  const leadMutation = useMutation({
    mutationFn: () => api.postLead({ name, phone, store_url: storeUrl, track }),
    onSuccess: () => {
      toast.success(t("landing.leadSuccess"))
      setName("")
      setPhone("")
      setStoreUrl("")
    },
    onError: (error: Error) => toast.error(error.message),
  })

  return (
    <div className="min-h-screen bg-gradient-to-b from-slate-50 via-white to-teal-50/40" dir={direction}>
      <header className="sticky top-0 z-20 border-b bg-white/80 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-4">
          <div className="font-bold text-lg text-teal-800">{t("brand.title")}</div>
          <nav className="flex items-center gap-2">
            <LanguageSwitcher />
            <Button variant="ghost" asChild>
              <a href={wa} target="_blank" rel="noreferrer">{t("nav.whatsapp")}</a>
            </Button>
            <Button asChild>
              <Link to="/login">{t("nav.login")}</Link>
            </Button>
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-16 px-4 py-14">
        <section className="grid items-center gap-10 lg:grid-cols-2">
          <div className="space-y-6">
            <p className="inline-flex items-center gap-2 rounded-full bg-teal-100 px-3 py-1 text-sm text-teal-900">
              <Sparkles className="size-4" />
              {t("landing.badge")}
            </p>
            <h1 className="text-4xl font-bold leading-tight text-slate-900 md:text-5xl">
              {t("landing.heroTitle")}
            </h1>
            <p className="text-lg leading-relaxed text-slate-600">{t("landing.heroBody")}</p>
            <div className="flex flex-wrap gap-3">
              <Button size="lg" asChild>
                <a href="#demo">{t("landing.bookDemo")}</a>
              </Button>
              <Button size="lg" variant="outline" asChild>
                <Link to="/login">{t("landing.tryDemo")}</Link>
              </Button>
            </div>
            <p className="text-sm text-muted-foreground">
              {t("landing.weeklyExample", { amount: formatEGP(16_400, language) })}
            </p>
          </div>
          <Card className="border-teal-200 shadow-lg shadow-teal-900/5">
            <CardHeader>
              <CardTitle>{t("landing.twoTracks")}</CardTitle>
              <CardDescription>{t("landing.sameConsole")}</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-2">
              <TrackCard
                title={t("landing.toolTrack")}
                desc={t("landing.toolDesc")}
                active={track === "tool"}
                onClick={() => setTrack("tool")}
                direction={direction}
              />
              <TrackCard
                title={t("landing.managedTrack")}
                desc={t("landing.managedDesc")}
                active={track === "managed"}
                onClick={() => setTrack("managed")}
                direction={direction}
              />
            </CardContent>
          </Card>
        </section>

        <section className="space-y-6">
          <h2 className="text-2xl font-bold">{t("landing.howItWorks")}</h2>
          <div className="grid gap-4 md:grid-cols-3">
            <Step icon={LineChart} title={t("landing.optimization")} text={t("landing.optimizationDesc")} />
            <Step icon={Zap} title={t("landing.agents")} text={t("landing.agentsDesc")} />
            <Step icon={Shield} title={t("landing.upload")} text={t("landing.uploadDesc")} />
          </div>
        </section>

        <section id="demo" className="grid gap-8 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>{t("landing.demoBooking")}</CardTitle>
              <CardDescription>
                {t("landing.selectedTrack")}: {track === "tool" ? t("landing.tool") : t("landing.managed")}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <LeadField label={t("landing.name")} value={name} onChange={setName} />
              <LeadField label={t("landing.phone")} value={phone} onChange={setPhone} placeholder="01xxxxxxxxx" />
              <LeadField label={t("landing.storeUrl")} value={storeUrl} onChange={setStoreUrl} placeholder="https://" />
              <Button className="w-full" disabled={leadMutation.isPending} onClick={() => leadMutation.mutate()}>
                {t("landing.submitLead")}
              </Button>
            </CardContent>
          </Card>
          <Card className="border-0 bg-slate-900 text-slate-50">
            <CardHeader>
              <CardTitle>{t("landing.quickChat")}</CardTitle>
              <CardDescription className="text-slate-300">{t("landing.salesQuestions")}</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="leading-relaxed text-slate-200">{t("landing.chatBody")}</p>
              <Button variant="secondary" asChild className="w-full">
                <a href={wa} target="_blank" rel="noreferrer">
                  <ArrowLeft className="me-2 size-4" />
                  {t("landing.openWhatsapp")}
                </a>
              </Button>
            </CardContent>
          </Card>
        </section>
      </main>

      <footer className="border-t py-8 text-center text-sm text-muted-foreground">
        {t("landing.footer")} · {new Date().getFullYear()}
      </footer>
    </div>
  )
}

function TrackCard({
  title,
  desc,
  active,
  onClick,
  direction,
}: {
  title: string
  desc: string
  active: boolean
  onClick: () => void
  direction: "rtl" | "ltr"
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      dir={direction}
      className={`rounded-xl border p-4 text-start transition ${
        active
          ? "border-teal-600 bg-teal-50 ring-2 ring-teal-600/30"
          : "border-border hover:bg-muted/50"
      }`}
    >
      <p className="font-semibold">{title}</p>
      <p className="mt-1 text-sm text-muted-foreground">{desc}</p>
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
        <Icon className="mb-2 size-8 text-teal-700" />
        <CardTitle className="text-lg">{title}</CardTitle>
      </CardHeader>
      <CardContent><p className="text-muted-foreground">{text}</p></CardContent>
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
  onChange: (value: string) => void
  placeholder?: string
}) {
  return (
    <div className="space-y-2">
      <Label>{label}</Label>
      <Input
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        dir="ltr"
        className="text-start"
      />
    </div>
  )
}
