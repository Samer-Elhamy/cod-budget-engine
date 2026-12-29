import { createFileRoute, Outlet, redirect } from "@tanstack/react-router"
import CodAppSidebar from "@/components/cod/AppSidebar"
import { SyncStoreFromRoute } from "@/components/cod/SyncStoreFromRoute"
import { StoreProvider } from "@/components/cod/StoreContext"
import {
  SidebarInset,
  SidebarProvider,
  SidebarTrigger,
} from "@/components/ui/sidebar"
import { isLoggedIn } from "@/hooks/useAuth"
import { useLanguage } from "@/i18n/LanguageProvider"
import { LanguageSwitcher } from "@/components/Common/LanguageSwitcher"

export const Route = createFileRoute("/app")({
  beforeLoad: () => {
    if (!isLoggedIn()) throw redirect({ to: "/login" })
  },
  component: AppLayout,
})

function AppLayout() {
  const defaultStore =
    import.meta.env.VITE_MOCK === "1" ? "store-cairo-1" : "store-cairo-1"

  return (
    <StoreProvider initialStoreId={defaultStore}>
      <SidebarProvider>
        <CodAppSidebar />
        <SidebarInset>
          <header className="sticky top-0 z-10 flex h-14 items-center gap-2 border-b bg-background px-4">
            <SidebarTrigger />
          </header>
          <main className="flex-1 p-4 md:p-6 max-w-7xl w-full mx-auto">
            <SyncStoreFromRoute />
            <Outlet />
          </main>
        </SidebarInset>
      </SidebarProvider>
    </StoreProvider>
  )
}