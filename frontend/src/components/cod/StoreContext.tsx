import { createContext, useContext, useMemo, useState } from "react"

const StoreContext = createContext<{
  storeId: string
  setStoreId: (id: string) => void
} | null>(null)

export function StoreProvider({
  initialStoreId,
  children,
}: {
  initialStoreId: string
  children: React.ReactNode
}) {
  const [storeId, setStoreId] = useState(initialStoreId)
  const value = useMemo(() => ({ storeId, setStoreId }), [storeId])
  return (
    <StoreContext.Provider value={value}>{children}</StoreContext.Provider>
  )
}

export function useStoreContext() {
  const ctx = useContext(StoreContext)
  if (!ctx) throw new Error("StoreProvider missing")
  return ctx
}