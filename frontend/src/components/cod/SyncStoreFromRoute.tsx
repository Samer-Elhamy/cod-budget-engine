import { useParams } from "@tanstack/react-router"
import { useEffect } from "react"
import { useStoreContext } from "./StoreContext"

export function SyncStoreFromRoute() {
  const { storeId } = useParams({ strict: false }) as { storeId?: string }
  const { setStoreId } = useStoreContext()

  useEffect(() => {
    if (storeId) setStoreId(storeId)
  }, [storeId, setStoreId])

  return null
}