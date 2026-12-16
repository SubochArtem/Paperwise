import type { QueryClient } from '@tanstack/react-query'
import { useQuery } from '@tanstack/react-query'
import { getGetAuthOptionsQueryKey, getMe } from '@/api/generated/identity/identity'
import type { Me } from '@/api/generated/model'
import { ApiError } from '@/api/client'

export const currentUserKey = ['auth', 'me'] as const

// null = not logged in; any other failure (API down) propagates.
async function fetchCurrentUser(): Promise<Me | null> {
  try {
    const response = await getMe()
    return response.status === 200 ? response.data : null
  } catch (error) {
    if (isUnauthorized(error)) return null
    throw error
  }
}

export const currentUserQuery = {
  queryKey: currentUserKey,
  queryFn: fetchCurrentUser,
  staleTime: Infinity,
  retry: false,
} as const

export function loadCurrentUser(queryClient: QueryClient): Promise<Me | null> {
  return queryClient.query({ ...currentUserQuery, staleTime: 'static' })
}

export function useCurrentUser(): Me | null {
  return useQuery(currentUserQuery).data ?? null
}

export function isUnauthorized(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401
}

const publicQueryKeys: readonly unknown[] = [getGetAuthOptionsQueryKey()[0]]

// Called when the session ends: drop every cached user response so nothing leaks to the next user.
// Public queries stay: the login page may already be mounted and observing them.
export function clearSession(queryClient: QueryClient): void {
  queryClient.removeQueries({
    predicate: (query) => !publicQueryKeys.includes(query.queryKey[0]),
  })
  queryClient.getMutationCache().clear()
  queryClient.setQueryData(currentUserKey, null)
}

// A 401 while logged in means the session expired: forget it and let the root route redirect.
export function endExpiredSession(
  queryClient: QueryClient,
  router: { invalidate: () => Promise<void> },
) {
  if (!queryClient.getQueryData(currentUserKey)) return
  clearSession(queryClient)
  void router.invalidate()
}

// Only same-origin paths, so a crafted ?redirect= cannot send the user to another site.
export function safeRedirect(target: string | undefined): string {
  return target?.startsWith('/') && !target.startsWith('//') ? target : '/'
}
