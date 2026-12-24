import { Link } from '@tanstack/react-router'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useCurrentUser } from '@/auth/session'
import { UserMenu } from '@/auth/user-menu'
import { usePackages } from '@/billing/quota'
import { ApiStatus } from '@/components/api-status'
import { BrandMark } from '@/components/brand-mark'
import { LanguageSwitcher } from '@/components/language-switcher'
import { navItems } from '@/components/nav'
import { ThemeToggle } from '@/components/theme-toggle'

export function AppLayout({ children }: { children: ReactNode }) {
  const { t } = useTranslation()
  const isDemo = useCurrentUser()?.role === 'demo'
  const canBuy = usePackages().enabled
  const items = navItems.filter(
    (item) => !(item.staffOnly && isDemo) && !(item.buyersOnly && !canBuy),
  )
  return (
    <div className="flex min-h-svh">
      <aside className="sticky top-0 flex h-svh w-56 shrink-0 flex-col overflow-y-auto bg-sidebar text-sidebar-foreground">
        <div className="flex items-center gap-2.5 px-5 pt-6 pb-5 text-xl font-bold tracking-tight text-sidebar-accent-foreground">
          <BrandMark className="size-7" />
          {t('app.name')}
        </div>
        <nav className="flex flex-1 flex-col gap-1 pl-2">
          {items.map(({ to, page, icon: Icon }) => (
            <Link
              key={to}
              to={to}
              activeOptions={{ exact: to === '/' }}
              className="nav-tab flex items-center gap-2.5 rounded-l-lg px-3 py-2 text-sm font-medium outline-none hover:bg-sidebar-accent hover:text-sidebar-accent-foreground focus-visible:ring-2 focus-visible:ring-sidebar-ring focus-visible:ring-inset"
            >
              <Icon className="size-4" />
              {t(`nav.${page}`)}
            </Link>
          ))}
        </nav>
        <div className="flex flex-col gap-3 p-4">
          <UserMenu />
          <ApiStatus />
          <div className="-ml-2 flex items-center gap-1 [&_button]:hover:bg-sidebar-accent [&_button]:hover:text-sidebar-accent-foreground [&_button]:aria-expanded:bg-sidebar-accent [&_button]:aria-expanded:text-sidebar-accent-foreground">
            <ThemeToggle />
            <LanguageSwitcher />
          </div>
        </div>
      </aside>
      <main className="min-w-0 flex-1 p-8">{children}</main>
    </div>
  )
}
