import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'
import { type SubmitEvent, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { getGoogleLoginUrl, useGetAuthOptions, useLogin } from '@/api/generated/identity/identity'
import { ApiError } from '@/api/client'
import { currentUserKey, isUnauthorized, safeRedirect } from '@/auth/session'
import { BrandMark } from '@/components/brand-mark'
import { LanguageSwitcher } from '@/components/language-switcher'
import { ThemeToggle } from '@/components/theme-toggle'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

export type GoogleError = 'failed' | 'passwordAccount'

export function LoginPage({
  redirectTo,
  googleError,
}: {
  redirectTo?: string
  googleError?: GoogleError
}) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const options = useGetAuthOptions({ query: { staleTime: Infinity, retry: false } })
  const googleEnabled = options.data?.status === 200 && options.data.data.google
  const login = useLogin({
    mutation: {
      onSuccess: async (response) => {
        if (response.status !== 200) return
        queryClient.setQueryData(currentUserKey, response.data)
        await navigate({ href: safeRedirect(redirectTo), replace: true })
      },
    },
  })

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    login.mutate({ data: { email, password } })
  }

  const error = login.isError
    ? isUnauthorized(login.error)
      ? t('login.wrongCredentials')
      : login.error instanceof ApiError && login.error.status === 429
        ? t('login.tooManyAttempts')
        : t('login.failed')
    : googleError === 'failed'
      ? t('login.googleFailed')
      : googleError === 'passwordAccount'
        ? t('login.googlePasswordAccount')
        : null

  return (
    <main className="flex min-h-svh flex-col items-center justify-center gap-10 overflow-hidden bg-sidebar p-4 text-sidebar-foreground">
      <div className="relative w-full max-w-sm">
        <span
          className="absolute inset-0 translate-x-3 rotate-3 rounded-xl bg-danger dark:bg-chart-3"
          aria-hidden
        />
        <span
          className="absolute inset-0 -translate-x-2 -rotate-2 rounded-xl bg-attention dark:bg-chart-4"
          aria-hidden
        />
        <form
          onSubmit={submit}
          className="relative flex flex-col gap-4 rounded-xl bg-card p-7 text-card-foreground"
        >
          <header className="flex flex-col gap-1">
            <h1 className="flex items-center gap-2.5 text-3xl font-bold">
              <BrandMark className="size-9" />
              {t('app.name')}
            </h1>
            <p className="text-sm text-muted-foreground">{t('login.subtitle')}</p>
          </header>
          {googleEnabled && (
            <>
              <Button asChild size="lg" variant="outline">
                {/* A full page load: the API redirects to Google and back. */}
                <a href={getGoogleLoginUrl({ redirect: safeRedirect(redirectTo) })}>
                  {t('login.google')}
                </a>
              </Button>
              <div className="flex items-center gap-3 text-xs text-muted-foreground">
                <span className="h-px flex-1 bg-border" />
                {t('login.or')}
                <span className="h-px flex-1 bg-border" />
              </div>
            </>
          )}
          <div className="flex flex-col gap-2">
            <Label htmlFor="email">{t('login.email')}</Label>
            <Input
              id="email"
              type="email"
              autoComplete="username"
              required
              autoFocus
              value={email}
              onChange={(e) => {
                setEmail(e.target.value)
              }}
            />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="password">{t('login.password')}</Label>
            <Input
              id="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => {
                setPassword(e.target.value)
              }}
            />
          </div>
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}
          <Button type="submit" size="lg" disabled={login.isPending}>
            {login.isPending ? t('login.submitting') : t('login.submit')}
          </Button>
        </form>
      </div>
      <div className="flex items-center gap-1 [&_button]:hover:bg-sidebar-accent [&_button]:hover:text-sidebar-accent-foreground [&_button]:aria-expanded:bg-sidebar-accent [&_button]:aria-expanded:text-sidebar-accent-foreground">
        <ThemeToggle />
        <LanguageSwitcher />
      </div>
    </main>
  )
}
