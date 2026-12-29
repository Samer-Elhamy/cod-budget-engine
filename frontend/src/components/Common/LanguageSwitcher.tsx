import { Languages } from "lucide-react"
import { useLanguage } from "@/i18n/LanguageProvider"
import { Button } from "@/components/ui/button"

export function LanguageSwitcher() {
  const { language, toggleLanguage, t } = useLanguage()
  const target = language === "ar" ? "en" : "ar"

  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      onClick={toggleLanguage}
      aria-label={target === "ar" ? t("language.switchToArabic") : t("language.switchToEnglish")}
      title={target === "ar" ? t("language.switchToArabic") : t("language.switchToEnglish")}
      className="gap-2"
    >
      <Languages className="size-4" />
      <span>{target === "ar" ? t("language.switchToArabic") : t("language.switchToEnglish")}</span>
    </Button>
  )
}
