import {
  MutationCache,
  QueryCache,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query"
import { createRouter, RouterProvider } from "@tanstack/react-router"
import { StrictMode } from "react"
import ReactDOM from "react-dom/client"
import { ThemeProvider } from "./components/theme-provider"
import { Toaster } from "./components/ui/sonner"
import "./index.css"
import { routeTree } from "./routeTree.gen"
import { LanguageProvider, useLanguage } from "./i18n/LanguageProvider"

const handleApiError = (error: Error) => {
  const msg = error.message ?? ""
  if (msg.includes("401") || msg.includes("غير مصرح") || msg.includes("Unauthorized")) {
    localStorage.removeItem("access_token")
    if (!window.location.pathname.startsWith("/login")) {
      window.location.href = "/login"
    }
  }
}

const queryClient = new QueryClient({
  queryCache: new QueryCache({ onError: handleApiError }),
  mutationCache: new MutationCache({ onError: handleApiError }),
})

const router = createRouter({ routeTree })

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router
  }
}

function AppProviders() {
  const { direction } = useLanguage()

  return (
    <ThemeProvider defaultTheme="light" storageKey="cod-ui-theme">
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
        <Toaster richColors closeButton dir={direction} />
      </QueryClientProvider>
    </ThemeProvider>
  )
}

async function boot() {
  if (import.meta.env.VITE_MOCK === "1") {
    const { worker } = await import("./mocks/browser")
    await worker.start({
      onUnhandledRequest: "bypass",
      serviceWorker: { url: "/mockServiceWorker.js" },
    })
  }

  ReactDOM.createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <LanguageProvider>
        <AppProviders />
      </LanguageProvider>
    </StrictMode>,
  )
}

boot()