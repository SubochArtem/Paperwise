import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { ApiKeyInfo } from '@/api/generated/model'
import { stubApi } from '@/test/api'
import { renderApp } from '@/test/render'

const KEY = 'pw_secretkeyvalue1234567890abcdefghijklmnopq'

const existing: ApiKeyInfo = {
  id: '00000000-0000-0000-0000-0000000000k1',
  name: 'ERP sync',
  hint: 'pw_AbCd',
  created_at: '2026-12-01T10:00:00Z',
  last_used_at: null,
}

function stubKeys(initial: ApiKeyInfo[], createStatus = 201) {
  let keys = initial
  const calls: string[] = []
  stubApi((url, init) => {
    const method = init.method ?? 'GET'
    if (url.pathname === '/api/export-targets') return Response.json([])
    if (url.pathname === '/api/export-targets/google-sheets-account') {
      return Response.json({ email: null })
    }
    if (url.pathname === '/api/mailboxes') return Response.json([])
    if (url.pathname.startsWith('/api/extraction')) return Response.json({})
    if (!url.pathname.startsWith('/api/api-keys')) return undefined
    calls.push(`${method} ${url.pathname}`)
    if (method === 'POST') {
      if (createStatus !== 201) {
        return Response.json({ detail: 'At most 10 API keys per user' }, { status: createStatus })
      }
      const body = JSON.parse(init.body as string) as { name: string }
      const created = { ...existing, id: 'new', name: body.name, hint: KEY.slice(0, 7) }
      keys = [created, ...keys]
      return Response.json({ ...created, key: KEY }, { status: 201 })
    }
    if (method === 'DELETE') {
      keys = keys.filter((key) => !url.pathname.endsWith(key.id))
      return new Response(null, { status: 204 })
    }
    return Response.json(keys)
  })
  return calls
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe('API key settings', () => {
  it('creates a key and shows it once', async () => {
    const calls = stubKeys([])
    renderApp('/settings')

    expect(await screen.findByText('No API keys yet.')).toBeInTheDocument()
    await userEvent.type(screen.getByRole('textbox', { name: 'Key name' }), 'Accounting')
    await userEvent.click(screen.getByRole('button', { name: 'Create key' }))

    expect(await screen.findByText(KEY)).toBeInTheDocument()
    expect(screen.getByText(/it is shown only once/)).toBeInTheDocument()
    expect(await screen.findByText('Accounting')).toBeInTheDocument()
    expect(calls).toContain('POST /api/api-keys')

    await userEvent.click(screen.getByRole('button', { name: 'Done' }))
    expect(screen.queryByText(KEY)).not.toBeInTheDocument()
  })

  it('links to the API documentation', async () => {
    stubKeys([])
    const { router } = renderApp('/settings')

    await userEvent.click(await screen.findByRole('link', { name: 'API documentation' }))

    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/developers')
    })
  })

  it('revokes a key after confirmation', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const calls = stubKeys([existing])
    renderApp('/settings')

    const item = (await screen.findByText('ERP sync')).closest('li')
    expect(item).not.toBeNull()
    expect(within(item as HTMLElement).getByText(/never used/)).toBeInTheDocument()
    await userEvent.click(within(item as HTMLElement).getByRole('button', { name: 'Revoke' }))

    expect(await screen.findByText('No API keys yet.')).toBeInTheDocument()
    expect(calls).toContain(`DELETE /api/api-keys/${existing.id}`)
  })

  it('explains the limit of keys', async () => {
    stubKeys([existing], 409)
    renderApp('/settings')

    await userEvent.type(await screen.findByRole('textbox', { name: 'Key name' }), 'One more')
    await userEvent.click(screen.getByRole('button', { name: 'Create key' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/limit of API keys/)
  })
})
