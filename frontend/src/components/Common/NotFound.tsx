import { Link } from "@tanstack/react-router"
import { Button } from "@/components/ui/button"
import { useLanguage } from "@/i18n/LanguageProvider"
import { LanguageSwitcher } from "@/components/Common/LanguageSwitcher"

const NotFound = () => {
  const { t, direction } = useLanguage()

  return (
    <div className="flex min-h-screen flex-col items-center justify-center p-4" data-testid="not-found" dir={direction}>
      <div className="mb-4 flex items-center gap-3">
        <span className="mb-4 text-6xl font-bold leading-none md:text-8xl">404</span>
        <LanguageSwitcher />
      </div>
      <h1 className="mb-2 text-2xl font-bold">{t("error.title")}</h1>
      <p className="mb-4 text-center text-lg text-muted-foreground">{t("notFound.body")}</p>
      <Link to="/"><Button className="mt-4">{t("notFound.back")}</Button></Link>
    </div>
  )
}

export default NotFound
