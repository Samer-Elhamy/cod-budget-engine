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

const formSchema = z.object({
  username: z.string().email({ message: "بريد غير صالح" }),
  password: z.string().min(8, { message: "كلمة المرور 8 أحرف على الأقل" }),
})

type FormData = z.infer<typeof formSchema>

export const Route = createFileRoute("/login")({
  component: Login,
  beforeLoad: async () => {
    if (isLoggedIn()) {
      throw redirect({
        to: "/stores/$storeId/dashboard",
        params: { storeId: "store-cairo-1" },
      })
    }
  },
})

function Login() {
  const { loginMutation } = useAuth()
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
          <div className="text-center space-y-2">
            <h1 className="text-2xl font-bold">دخول الكونسول</h1>
            <p className="text-sm text-muted-foreground">
              أدوار: مالك متجر · ميديا باير · تشغيل · أدمن
            </p>
          </div>
          <FormField
            control={form.control}
            name="username"
            render={({ field }) => (
              <FormItem>
                <FormLabel>البريد</FormLabel>
                <FormControl>
                  <Input data-testid="email-input" type="email" {...field} />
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
                <FormLabel>كلمة المرور</FormLabel>
                <FormControl>
                  <PasswordInput data-testid="password-input" {...field} />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />
          <LoadingButton type="submit" loading={loginMutation.isPending}>
            تسجيل الدخول
          </LoadingButton>
          <p className="text-center text-sm">
            <Link to="/" className="underline">
              العودة للصفحة الرئيسية
            </Link>
          </p>
        </form>
      </Form>
    </AuthLayout>
  )
}