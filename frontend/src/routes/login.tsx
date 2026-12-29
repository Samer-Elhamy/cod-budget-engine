import { zodResolver } from "@hookform/resolvers/zod"
import { createFileRoute, Link, redirect } from "@tanstack/react-router"
import { useForm } from "react-hook-form"
import { z } from "zod"
import { AuthLayout } from "@/components/Common/AuthLayout"
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form"
import { Input } from "@/components/ui/input"
import { LoadingButton } from "@/components/ui/loading-button"
import { PasswordInput } from "@/components/ui/password-input"
import useAuth, { isLoggedIn } from "@/hooks/useAuth"
import { useLanguage } from "@/i18n/LanguageProvider"

type FormData = {
  username: string
  password: string
}

export const Route = createFileRoute("/login")({
  component: Login,
  beforeLoad: async () => {
    if (isLoggedIn()) throw redirect({ to: "/app" })
  },
})

function Login() {
  const { t } = useLanguage()
  const { loginMutation } = useAuth()
  const formSchema = z.object({
    username: z.string().email({ message: t("login.invalidEmail") }),
    password: z.string().min(8, { message: t("login.passwordMin") }),
  })
  const form = useForm<FormData>({
    resolver: zodResolver(formSchema),
    defaultValues: {
      username: import.meta.env.VITE_MOCK === "1" ? "buyer@demo.eg" : "",
      password: import.meta.env.VITE_MOCK === "1" ? "demo1234" : "",
    },
  })

  return (
    <AuthLayout>
      <Form {...form}>
        <form
          onSubmit={form.handleSubmit((data) => loginMutation.mutate(data))}
          className="flex flex-col gap-6"
        >
          <div className="space-y-2 text-center">
            <h1 className="text-2xl font-bold">{t("login.title")}</h1>
            <p className="text-sm text-muted-foreground">{t("login.roles")}</p>
          </div>
          <FormField
            control={form.control}
            name="username"
            render={({ field }) => (
              <FormItem>
                <FormLabel>{t("login.email")}</FormLabel>
                <FormControl>
                  <Input data-testid="email-input" type="email" dir="ltr" {...field} />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />
          <FormField
            control={form.control}
            name="password"
            render={({ field }) => (
              <FormItem>
                <FormLabel>{t("login.password")}</FormLabel>
                <FormControl>
                  <PasswordInput data-testid="password-input" {...field} />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />
          <LoadingButton type="submit" loading={loginMutation.isPending}>
            {t("login.submit")}
          </LoadingButton>
          <p className="text-center text-sm">
            <Link to="/" className="underline">{t("login.backHome")}</Link>
          </p>
        </form>
      </Form>
    </AuthLayout>
  )
}
