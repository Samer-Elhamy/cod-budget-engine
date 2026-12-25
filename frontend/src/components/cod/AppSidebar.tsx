import { Link, useRouterState } from "@tanstack/react-router"
import {
  BarChart3,
  Beaker,
  ClipboardList,
  FileBarChart,
  LayoutDashboard,
  MessageCircleQuestion,
  Server,
  Upload,
} from "lucide-react"
import useAuth from "@/hooks/useAuth"
import { cn } from "@/lib/utils"
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
} from "@/components/ui/sidebar"
import { Button } from "@/components/ui/button"
import { StoreSwitcher } from "./StoreSwitcher"
import { useStoreContext } from "./StoreContext"

export default function CodAppSidebar() {
  const { storeId } = useStoreContext()
  const { user, logout } = useAuth()
  const pathname = useRouterState({ select: (s) => s.location.pathname })
  const base = `/app/stores/${storeId}`

  const items = [
    { to: `${base}/dashboard`, label: "لوحة المتجر", icon: LayoutDashboard },
    { to: `${base}/upload`, label: "رفع البيانات", icon: Upload },
    { to: `${base}/plan`, label: "الخطة الأسبوعية", icon: ClipboardList },
    { to: `${base}/changelog`, label: "سجل التغييرات", icon: FileBarChart },
    { to: `${base}/ask`, label: "اسأل الفريق", icon: MessageCircleQuestion },
    { to: `${base}/reports`, label: "التقرير الشهري", icon: BarChart3 },
    { to: "/app/experiments", label: "التجارب", icon: Beaker },
    { to: "/app/system", label: "حالة النظام", icon: Server },
  ]

  return (
    <Sidebar side="right" dir="rtl">
      <SidebarHeader className="gap-3 border-b border-sidebar-border p-4">
        <div className="flex items-center gap-2">
          <div
            className={cn(
              "size-9 rounded-lg bg-primary text-primary-foreground",
              "flex items-center justify-center font-bold text-sm",
            )}
          >
            COD
          </div>
          <div>
            <p className="font-semibold leading-tight">محرك الميزانية</p>
            <p className="text-xs text-muted-foreground">أرقام من الكود</p>
          </div>
        </div>
        <StoreSwitcher />
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupLabel>الكونسول</SidebarGroupLabel>
          <SidebarMenu>
            {items.map((item) => (
              <SidebarMenuItem key={item.to}>
                <SidebarMenuButton
                  asChild
                  isActive={pathname.startsWith(item.to)}
                >
                  <Link to={item.to}>
                    <item.icon className="size-4" />
                    <span>{item.label}</span>
                  </Link>
                </SidebarMenuButton>
              </SidebarMenuItem>
            ))}
          </SidebarMenu>
        </SidebarGroup>
      </SidebarContent>
      <SidebarFooter className="border-t border-sidebar-border p-4">
        <p className="text-sm text-muted-foreground truncate">
          {user?.full_name ?? user?.email}
        </p>
        <Button
          variant="outline"
          size="sm"
          className="w-full mt-2"
          onClick={logout}
        >
          تسجيل الخروج
        </Button>
      </SidebarFooter>
    </Sidebar>
  )
}