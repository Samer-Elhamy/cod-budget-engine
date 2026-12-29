import { Link } from "@tanstack/react-router"
import { Button } from "@/components/ui/button"
import { useLanguage } from "@/i18n/LanguageProvider"
import { LanguageSwitcher } from "@/components/Common/LanguageSwitcher"

const ErrorComponent = () => {
  const { t, direction } = useLanguage()

  return (
    <div className="flex min-h-screen flex-col items-center justify-center p-4" data-testid="error-component" dir={direction}>
      <div className="mb-4 flex items-center gap-3">
        <span className="mb-4 text-6xl font-bold leading-none md:text-8xl">!</span>
        <LanguageSwitcher />
      </div>
      <h1 className="mb-2 text-2xl font-bold">{t("error.title")}</h1>
      <p className="z-10 mb-4 text-center text-lg text-muted-foreground">{t("error.body")}</p>
      <Link to="/"><Button>{t("error.home")}</Button></Link>
    </div>
  )
}

export default ErrorComponent
