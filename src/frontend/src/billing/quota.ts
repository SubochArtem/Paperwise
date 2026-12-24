import { useGetQuota, useListPackages } from '@/api/generated/billing/billing'
import type { PackageOut } from '@/api/generated/model'
import { useCurrentUser } from '@/auth/session'

export interface Quota {
  limit: number
  used: number
  purchased: number
  remaining: number
}

// Undefined for staff, who have no limit, and while loading.
export function useQuota(refetchInterval: number | false = false): Quota | undefined {
  const isDemo = useCurrentUser()?.role === 'demo'
  // Documents also arrive by Telegram, email and API, so the cached quota may be behind.
  const { data } = useGetQuota({ query: { enabled: isDemo, staleTime: 0, refetchInterval } })
  if (data?.status !== 200) return undefined
  const { limit, used, purchased, remaining } = data.data
  if (limit === null || used === null || purchased === null || remaining === null) return undefined
  return { limit, used, purchased, remaining }
}

export function usePackages(): {
  packages: PackageOut[]
  enabled: boolean
  isError: boolean
  isPending: boolean
  supportEmail: string | null
} {
  const isDemo = useCurrentUser()?.role === 'demo'
  const { data, isError, isPending } = useListPackages({
    query: { enabled: isDemo, staleTime: Infinity },
  })
  const list = data?.status === 200 ? data.data : undefined
  return {
    packages: list?.items ?? [],
    enabled: list?.purchases_enabled ?? false,
    isError,
    isPending,
    supportEmail: list?.support_email ?? null,
  }
}
