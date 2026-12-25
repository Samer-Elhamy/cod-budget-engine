import { createFileRoute, redirect } from "@tanstack/react-router"

export const Route = createFileRoute("/_app/")({
  beforeLoad: () => {
    throw redirect({
      to: "/app/stores/$storeId/dashboard",
      params: { storeId: "store-cairo-1" },
    })
  },
})