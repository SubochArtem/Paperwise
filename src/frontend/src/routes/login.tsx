import { createFileRoute } from '@tanstack/react-router'
import { LoginPage, type GoogleError } from '@/auth/login-page'

const googleErrors = new Map<string, GoogleError>([
  ['google', 'failed'],
  ['google_password', 'passwordAccount'],
])

export interface LoginSearch {
  redirect?: string
  error?: string
}

export const Route = createFileRoute('/login')({
  validateSearch: (search: Record<string, unknown>): LoginSearch => ({
    redirect: typeof search.redirect === 'string' ? search.redirect : undefined,
    error: typeof search.error === 'string' ? search.error : undefined,
  }),
  component: LoginRoute,
})

function LoginRoute() {
  const { redirect, error } = Route.useSearch()
  return <LoginPage redirectTo={redirect} googleError={googleErrors.get(error ?? '')} />
}
