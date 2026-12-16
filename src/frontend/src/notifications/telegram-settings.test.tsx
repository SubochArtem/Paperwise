import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { TelegramLinkInfo, TelegramStatus } from '@/api/generated/model'
import { meResponse, stubApi, testUser } from '@/test/api'
import { renderApp } from '@/test/render'

const LINK_URL = 'https://t.me/paperwise_bot?start=abc123'

function status(link: TelegramStatus['link'] = null): TelegramStatus {
  return { enabled: true, bot_username: 'paperwise_bot', link }
}

const linked = status({ username: 'alice', linked_at: '2026-12-08T10:00:00Z', muted: [] })

function stubTelegram(initial: TelegramStatus) {
  let current = initial
  const calls: string[] = []
  stubApi((url, init) => {
    const method = init.method ?? 'GET'
    if (url.pathname === '/api/export-targets') return Response.json([])
    if (url.pathname === '/api/export-targets/google-sheets-account') {
      return Response.json({ email: null })
    }
    if (!url.pathname.startsWith('/api/telegram')) return undefined
    calls.push(`${method} ${url.pathname}`)
    if (method === 'POST') {
      return Response.json({ url: LINK_URL, expires_at: '2026-12-08T10:15:00Z' }, { status: 201 })
    }
    if (method === 'PUT' && current.link) {
      const body = JSON.parse(init.body as string) as Pick<TelegramLinkInfo, 'muted'>
      current = status({ ...current.link, muted: body.muted })
      return Response.json(current.link)
    }
    if (method === 'DELETE') {
      current = status()
      return new Response(null, { status: 204 })
    }
    return Response.json(current)
  })
  return {
    calls,
    set(next: TelegramStatus) {
      current = next
    },
  }
}

afterEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('Telegram settings', () => {
  it('explains that the bot is not configured', async () => {
    stubTelegram({ enabled: false, bot_username: null, link: null })
    renderApp('/settings')

    expect(await screen.findByText(/bot is not configured on the server/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Connect Telegram' })).not.toBeInTheDocument()
  })

  it('connects through a one-time link and waits for the bot', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const api = stubTelegram(status())
    renderApp('/settings')

    expect(
      await screen.findByText('Your account is not connected to @paperwise_bot.'),
    ).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Connect Telegram' }))

    const open = await screen.findByRole('link', { name: 'Open Telegram' })
    expect(open).toHaveAttribute('href', LINK_URL)
    expect(screen.getByRole('status')).toHaveTextContent('Waiting for confirmation…')

    api.set(linked)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000)
    })

    expect(await screen.findByText('@alice')).toBeInTheDocument()
    expect(screen.getByText('Connected')).toBeInTheDocument()
    expect(api.calls).toContain('POST /api/telegram/link-code')
  })

  it('turns message kinds off and on', async () => {
    const telegram = stubTelegram(linked)
    renderApp('/settings')

    const approved = await screen.findByRole('checkbox', { name: /^Approved/ })
    expect(approved).toBeChecked()
    await userEvent.click(approved)

    expect(telegram.calls).toContain('PUT /api/telegram/preferences')
    await waitFor(() => {
      expect(screen.getByRole('checkbox', { name: /^Approved/ })).not.toBeChecked()
    })
    expect(screen.getByRole('checkbox', { name: /^Needs review/ })).toBeChecked()
  })

  it('disconnects after confirmation', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const api = stubTelegram(linked)
    renderApp('/settings')

    await userEvent.click(await screen.findByRole('button', { name: 'Disconnect' }))

    expect(await screen.findByRole('button', { name: 'Connect Telegram' })).toBeInTheDocument()
    expect(api.calls).toContain('DELETE /api/telegram/link')
  })

  it('is offered to demo users without administration sections', async () => {
    const fetchMock = stubApi((url) => {
      if (url.pathname === '/api/auth/me') {
        return meResponse({
          ...testUser,
          role: 'demo',
          document_quota: { limit: 20, used: 0, remaining: 20 },
        })
      }
      if (url.pathname === '/api/telegram') return Response.json(status())
      if (url.pathname === '/api/mailboxes') return Response.json([])
      if (url.pathname === '/api/export-targets') return Response.json([])
      return undefined
    })
    renderApp('/settings')

    expect(await screen.findByRole('button', { name: 'Connect Telegram' })).toBeInTheDocument()
    const paths = fetchMock.mock.calls.map(([input]) => new URL(input, 'http://localhost').pathname)
    expect(paths.filter((path) => path.startsWith('/api/extraction'))).toEqual([])
  })
})
