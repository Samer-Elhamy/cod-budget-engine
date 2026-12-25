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
import { useStoreContext } from "./StoreContext"

export function StoreSwitcher() {
  const { storeId, setStoreId } = useStoreContext()
  const navigate = useNavigate()
  const pathname = useRouterState({ select: (s) => s.location.pathname })
  const { data: stores = [] } = useQuery({
    queryKey: ["stores"],
    queryFn: () => api.getStores(),
  })

  const onChange = (id: string) => {
    setStoreId(id)
    const match = pathname.match(/\/stores\/[^/]+\/(\w+)/)
    const tail = match?.[1] ?? "dashboard"
    const to =
      tail === "upload"
        ? "/stores/$storeId/upload"
        : tail === "plan"
          ? "/stores/$storeId/plan"
          : tail === "changelog"
            ? "/stores/$storeId/changelog"
            : tail === "ask"
              ? "/stores/$storeId/ask"
              : tail === "reports"
                ? "/stores/$storeId/reports"
                : "/stores/$storeId/dashboard"
    navigate({ to, params: { storeId: id } })
  }

  return (
    <Select value={storeId} onValueChange={onChange}>
      <SelectTrigger className="w-[220px]" aria-label="اختيار المتجر">
        <SelectValue placeholder="المتجر" />
      </SelectTrigger>
      <SelectContent>
        {stores.map((s) => (
          <SelectItem key={s.id} value={s.id}>
            {s.name}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}