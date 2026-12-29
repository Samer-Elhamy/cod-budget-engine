import { createFileRoute, Outlet, redirect } from "@tanstack/react-router"
import CodAppSidebar from "@/components/cod/AppSidebar"
import { SyncStoreFromRoute } from "@/components/cod/SyncStoreFromRoute"
import { StoreProvider } from "@/components/cod/StoreContext"
import { LanguageSwitcher } from "@/components/Common/LanguageSwitcher"
import {
  SidebarInset,
  SidebarProvider,
  SidebarTrigger,
} from "@/components/ui/sidebar"
import { isLoggedIn } from "@/hooks/useAuth"

export const Route = createFileRoute("/app")({
  beforeLoad: () => {
    if (!isLoggedIn()) throw redirect({ to: "/login" })
  },
  component: AppLayout,
})

function AppLayout() {
  const defaultStore = "store-cairo-1"

  return (
    <StoreProvider initialStoreId={defaultStore}>
      <SidebarProvider>
        <CodAppSidebar />
        <SidebarInset>
          <header className="sticky top-0 z-10 flex h-14 items-center justify-between gap-2 border-b bg-background px-4">
            <SidebarTrigger />
            <LanguageSwitcher />
          </header>
          <main className="mx-auto w-full max-w-7xl flex-1 p-4 md:p-6">
            <SyncStoreFromRoute />
            <Outlet />
          </main>
        </SidebarInset>
      </SidebarProvider>
    </StoreProvider>
  )
}
