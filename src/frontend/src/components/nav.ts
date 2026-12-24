import type { LucideIcon } from 'lucide-react'
import {
  Building2,
  ClipboardCheck,
  CreditCard,
  FileSignature,
  FileText,
  FlaskConical,
  Inbox,
  Send,
  LayoutDashboard,
  Settings,
} from 'lucide-react'
import type { Translation } from '@/i18n/locales/en'

export type PageKey = keyof Translation['nav']

export interface NavItem {
  to:
    | '/'
    | '/documents'
    | '/review'
    | '/contracts'
    | '/counterparties'
    | '/exports'
    | '/dashboard'
    | '/evals'
    | '/billing'
    | '/settings'
  page: PageKey
  icon: LucideIcon
  // Administration pages; the API answers 403 to demo users there.
  staffOnly?: boolean
  // Shown to users with a document limit once purchases are configured.
  buyersOnly?: boolean
}

export const navItems: readonly NavItem[] = [
  { to: '/', page: 'inbox', icon: Inbox },
  { to: '/documents', page: 'documents', icon: FileText },
  { to: '/review', page: 'review', icon: ClipboardCheck },
  { to: '/contracts', page: 'contracts', icon: FileSignature },
  { to: '/counterparties', page: 'counterparties', icon: Building2 },
  { to: '/exports', page: 'exports', icon: Send },
  { to: '/dashboard', page: 'dashboard', icon: LayoutDashboard },
  { to: '/evals', page: 'evals', icon: FlaskConical, staffOnly: true },
  { to: '/billing', page: 'billing', icon: CreditCard, buyersOnly: true },
  { to: '/settings', page: 'settings', icon: Settings },
]

export function isStaffOnlyPath(pathname: string): boolean {
  return navItems.some(
    ({ to, staffOnly }) => staffOnly && (pathname === to || pathname.startsWith(`${to}/`)),
  )
}
