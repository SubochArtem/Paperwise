import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import type { MailboxIn, MailboxOut } from '@/api/generated/model'
import { meResponse, stubApi, testUser } from '@/test/api'
import { renderApp } from '@/test/render'

const MAILBOX_ID = '00000000-0000-0000-0000-0000000000a1'

function makeMailbox(overrides: Partial<MailboxOut> = {}): MailboxOut {
  return {
    id: MAILBOX_ID,
    name: 'Accounts payable',
    host: 'imap.example.com',
    port: 993,
    use_ssl: true,
    username: 'ap@example.com',
    folder: 'INBOX',
    enabled: true,
    last_polled_at: null,
    last_error: null,
    created_at: '2026-12-09T00:00:00Z',
    ...overrides,
  }
}

function bodyOf(init: RequestInit): MailboxIn {
  return JSON.parse(typeof init.body === 'string' ? init.body : '{}') as MailboxIn
}

describe('Mailbox settings', () => {
  it('adds a mailbox', async () => {
    const mailboxes: MailboxOut[] = []
    const sent: MailboxIn[] = []
    stubApi((url, init) => {
      if (url.pathname !== '/api/mailboxes') return undefined
      if (init.method === 'POST') {
        sent.push(bodyOf(init))
        mailboxes.push(makeMailbox())
        return Response.json(mailboxes[0], { status: 201 })
      }
      return Response.json(mailboxes)
    })
    renderApp('/settings')

    expect(await screen.findByText('No mailboxes yet.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Add mailbox' }))
    await userEvent.type(screen.getByLabelText('Name'), 'Accounts payable')
    await userEvent.type(screen.getByLabelText('IMAP server'), 'imap.example.com')
    await userEvent.type(screen.getByLabelText('Username'), 'ap@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'secret')
    await userEvent.click(screen.getByRole('button', { name: 'Add' }))

    expect(await screen.findByText(/ap@example.com · imap.example.com:993 · INBOX/)).toBeVisible()
    expect(sent).toEqual([
      {
        name: 'Accounts payable',
        host: 'imap.example.com',
        port: 993,
        use_ssl: true,
        username: 'ap@example.com',
        folder: 'INBOX',
        enabled: true,
        password: 'secret',
      },
    ])
  })

  it('shows the last error and disables without sending the password', async () => {
    let mailbox = makeMailbox({ last_error: 'AUTHENTICATIONFAILED' })
    const updates: MailboxIn[] = []
    stubApi((url, init) => {
      if (url.pathname === '/api/mailboxes') return Response.json([mailbox])
      if (url.pathname !== `/api/mailboxes/${MAILBOX_ID}`) return undefined
      const body = bodyOf(init)
      updates.push(body)
      mailbox = { ...mailbox, enabled: body.enabled ?? true }
      return Response.json(mailbox)
    })
    renderApp('/settings')

    expect(await screen.findByText(/AUTHENTICATIONFAILED/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Disable' }))

    expect(await screen.findByRole('button', { name: 'Enable' })).toBeInTheDocument()
    expect(updates).toHaveLength(1)
    expect(updates[0]).toMatchObject({ enabled: false })
    expect(updates[0]).not.toHaveProperty('password')
  })

  describe('for a demo user', () => {
    const demo = () =>
      meResponse({
        ...testUser,
        role: 'demo',
        document_quota: { limit: 20, used: 0, remaining: 20 },
      })

    it('allows one mailbox', async () => {
      stubApi((url) => {
        if (url.pathname === '/api/auth/me') return demo()
        if (url.pathname === '/api/telegram') return undefined
        if (url.pathname === '/api/mailboxes') return Response.json([makeMailbox()])
        return undefined
      })
      renderApp('/settings')

      expect(await screen.findByText('Accounts payable')).toBeInTheDocument()
      expect(screen.getByText(/Connect one mailbox of yours/)).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'Add mailbox' })).not.toBeInTheDocument()
    })

    it('explains that the server must be public', async () => {
      stubApi((url, init) => {
        if (url.pathname === '/api/auth/me') return demo()
        if (url.pathname !== '/api/mailboxes') return undefined
        if (init.method === 'POST') {
          return Response.json({ detail: 'mailbox_host_not_public' }, { status: 422 })
        }
        return Response.json([])
      })
      renderApp('/settings')

      await userEvent.click(await screen.findByRole('button', { name: 'Add mailbox' }))
      await userEvent.type(screen.getByLabelText('Name'), 'Mine')
      await userEvent.type(screen.getByLabelText('IMAP server'), '192.168.0.10')
      await userEvent.type(screen.getByLabelText('Username'), 'me@example.com')
      await userEvent.type(screen.getByLabelText('Password'), 'secret')
      await userEvent.click(screen.getByRole('button', { name: 'Add' }))

      expect(await screen.findByRole('alert')).toHaveTextContent(
        'The IMAP server must be a public address.',
      )
    })
  })
})
