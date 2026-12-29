import { useQuery } from "@tanstack/react-query"
import { useNavigate, useRouterState } from "@tanstack/react-router"
import { api } from "@/api"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { useLanguage } from "@/i18n/LanguageProvider"
import { useStoreContext } from "./StoreContext"

export function StoreSwitcher() {
  const { t } = useLanguage()
  const { storeId, setStoreId } = useStoreContext()
  const navigate = useNavigate()
  const pathname = useRouterState({ select: (s) => s.location.pathname })
  const { data: stores = [] } = useQuery({
    queryKey: ["stores"],
    queryFn: () => api.getStores(),
  })

  const onChange = (id: string) => {
    setStoreId(id)
    const match = pathname.match(/\/app\/stores\/[^/]+\/(\w+)/)
    const tail = match?.[1] ?? "dashboard"
    navigate({ to: `/app/stores/${id}/${tail}` })
  }

  return (
    <Select value={storeId} onValueChange={onChange}>
      <SelectTrigger className="w-[220px]" aria-label={t("common.selectStore")}>
        <SelectValue placeholder={t("common.store")} />
      </SelectTrigger>
      <SelectContent>
        {stores.map((store) => (
          <SelectItem key={store.id} value={store.id}>
            {store.name}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}
