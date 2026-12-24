import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'
import { LogOut } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { useLogout } from '@/api/generated/identity/identity'
import { clearSession, currentUserKey, useCurrentUser } from '@/auth/session'
import { Button } from '@/components/ui/button'

export function UserMenu() {
  const { t } = useTranslation()
  const user = useCurrentUser()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const logout = useLogout({
    mutation: {
      // Leave the app first so its queries unmount instead of refetching into a 401.
      onSuccess: async () => {
        queryClient.setQueryData(currentUserKey, null)
        await navigate({ to: '/login' })
        clearSession(queryClient)
      },
    },
  })

  if (!user) return null
  return (
    <div className="flex items-center justify-between gap-2">
      <span className="truncate text-xs" title={user.email}>
        {user.email}
      </span>
      <Button
        variant="ghost"
        size="icon-xs"
        className="hover:bg-sidebar-accent hover:text-sidebar-accent-foreground"
        aria-label={t('login.logout')}
        title={t('login.logout')}
        disabled={logout.isPending}
        onClick={() => {
          logout.mutate()
        }}
      >
        <LogOut />
      </Button>
    </div>
  )
}
