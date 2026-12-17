import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { ExportJobOut, ExportTargetIn, ExportTargetOut } from '@/api/generated/model'
import { meResponse, stubApi, testUser } from '@/test/api'
import { renderApp } from '@/test/render'

const TARGET_ID = '00000000-0000-0000-0000-0000000000e1'
const JOB_ID = '00000000-0000-0000-0000-0000000000f1'
const HOOK_URL = 'https://erp.example.com/hook'
const SPREADSHEET_ID = '1O39q-pTf5B1V_PpIRw96kodz6MA17-XzON5QgX5qWyc'
const SA_EMAIL = 'paperwise@project.iam.gserviceaccount.com'

function makeTarget(overrides: Partial<ExportTargetOut> = {}): ExportTargetOut {
  return {
    id: TARGET_ID,
    name: 'ERP',
    enabled: true,
    config: { kind: 'webhook', url: HOOK_URL, has_secret: false },
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
    ...overrides,
  }
}

function makeJob(overrides: Partial<ExportJobOut> = {}): ExportJobOut {
  return {
    id: JOB_ID,
    document_id: '00000000-0000-0000-0000-000000000001',
    filename: 'invoice-7.pdf',
    target_id: TARGET_ID,
    target_name: 'ERP',
    status: 'failed',
    attempts: 1,
    response_status: 400,
    error: 'HTTP 400',
    created_at: '2026-12-01T10:00:00Z',
    completed_at: '2026-12-01T10:00:02Z',
    ...overrides,
  }
}

function bodyOf(init: RequestInit): unknown {
  return typeof init.body === 'string' ? JSON.parse(init.body) : undefined
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe('Export targets settings', () => {
  it('creates a target with a signing secret', async () => {
    const targets: ExportTargetOut[] = []
    const sent: ExportTargetIn[] = []
    stubApi((url, init) => {
      if (url.pathname !== '/api/export-targets') return undefined
      if (init.method === 'POST') {
        const body = bodyOf(init) as ExportTargetIn
        sent.push(body)
        targets.push(
          makeTarget({
            name: body.name,
            config: { kind: 'webhook', url: HOOK_URL, has_secret: true },
          }),
        )
        return Response.json(targets[0], { status: 201 })
      }
      return Response.json(targets)
    })
    renderApp('/settings')

    expect(await screen.findByText(/No targets yet/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Add target' }))
    await userEvent.type(screen.getByLabelText('Name'), 'ERP')
    await userEvent.type(screen.getByLabelText('Webhook URL'), 'https://erp.example.com/hook')
    await userEvent.type(screen.getByLabelText('Signing secret'), 's3cret')
    await userEvent.click(screen.getByRole('button', { name: 'Create' }))

    expect(await screen.findByText('Requests are signed (HMAC-SHA256)')).toBeInTheDocument()
    expect(screen.queryByRole('form')).not.toBeInTheDocument()
    expect(sent).toEqual([
      {
        name: 'ERP',
        enabled: true,
        config: { kind: 'webhook', url: 'https://erp.example.com/hook', secret: 's3cret' },
      },
    ])
  })

  it('disables a target and explains why it cannot be deleted', async () => {
    let target = makeTarget()
    const updates: ExportTargetIn[] = []
    stubApi((url, init) => {
      if (url.pathname === '/api/export-targets') return Response.json([target])
      if (url.pathname !== `/api/export-targets/${TARGET_ID}`) return undefined
      if (init.method === 'PUT') {
        const body = bodyOf(init) as ExportTargetIn
        updates.push(body)
        target = { ...target, enabled: body.enabled ?? true }
        return Response.json(target)
      }
      if (init.method === 'DELETE') {
        return Response.json({ detail: 'Target has export jobs' }, { status: 409 })
      }
      return undefined
    })
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    renderApp('/settings')

    await userEvent.click(await screen.findByRole('button', { name: 'Disable' }))
    expect(await screen.findByRole('button', { name: 'Enable' })).toBeInTheDocument()
    expect(screen.getByText('Disabled')).toBeInTheDocument()
    expect(updates).toEqual([
      { name: 'ERP', enabled: false, config: { kind: 'webhook', url: HOOK_URL } },
    ])

    await userEvent.click(screen.getByRole('button', { name: 'Delete' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('cannot be deleted')
  })

  it('keeps the stored secret unless a new one is typed', async () => {
    const updates: ExportTargetIn[] = []
    const target = makeTarget({ config: { kind: 'webhook', url: HOOK_URL, has_secret: true } })
    stubApi((url, init) => {
      if (url.pathname === '/api/export-targets') return Response.json([target])
      if (url.pathname === `/api/export-targets/${TARGET_ID}` && init.method === 'PUT') {
        updates.push(bodyOf(init) as ExportTargetIn)
        return Response.json(target)
      }
      return undefined
    })
    renderApp('/settings')

    await userEvent.click(await screen.findByRole('button', { name: 'Edit' }))
    const form = screen.getByRole('form', { name: 'Edit export target' })
    const name = within(form).getByLabelText('Name')
    await userEvent.clear(name)
    await userEvent.type(name, 'ERP prod')
    await userEvent.click(within(form).getByRole('button', { name: 'Save' }))

    await waitFor(() => {
      expect(updates).toHaveLength(1)
    })
    expect(updates[0]).toEqual({
      name: 'ERP prod',
      enabled: true,
      config: { kind: 'webhook', url: HOOK_URL },
    })
  })
  it('creates a Google Sheets target from a spreadsheet link', async () => {
    const sent: ExportTargetIn[] = []
    const targets: ExportTargetOut[] = []
    stubApi((url, init) => {
      if (url.pathname === '/api/export-targets/google-sheets-account') {
        return Response.json({ email: SA_EMAIL })
      }
      if (url.pathname !== '/api/export-targets') return undefined
      if (init.method === 'POST') {
        sent.push(bodyOf(init) as ExportTargetIn)
        targets.push(
          makeTarget({
            name: 'Accounting',
            config: {
              kind: 'google_sheets',
              spreadsheet_id: SPREADSHEET_ID,
              invoices_sheet: 'Invoices',
              lines_sheet: 'Lines',
            },
          }),
        )
        return Response.json(targets[0], { status: 201 })
      }
      return Response.json(targets)
    })
    renderApp('/settings')

    await userEvent.click(await screen.findByRole('button', { name: 'Add target' }))
    await userEvent.click(screen.getByRole('radio', { name: 'Google Sheets' }))
    expect(screen.queryByLabelText('Webhook URL')).not.toBeInTheDocument()
    expect(await screen.findByText(SA_EMAIL)).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Name'), 'Accounting')
    await userEvent.type(
      screen.getByLabelText('Spreadsheet'),
      `https://docs.google.com/spreadsheets/d/${SPREADSHEET_ID}/edit`,
    )
    await userEvent.type(screen.getByLabelText('Line items sheet'), 'Lines')
    await userEvent.click(screen.getByRole('button', { name: 'Create' }))

    expect(await screen.findByText('Sheets "Invoices" and "Lines"')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open spreadsheet' })).toHaveAttribute(
      'href',
      `https://docs.google.com/spreadsheets/d/${SPREADSHEET_ID}/edit`,
    )
    expect(sent).toEqual([
      {
        name: 'Accounting',
        enabled: true,
        config: {
          kind: 'google_sheets',
          spreadsheet_id: `https://docs.google.com/spreadsheets/d/${SPREADSHEET_ID}/edit`,
          invoices_sheet: 'Invoices',
          lines_sheet: 'Lines',
        },
      },
    ])
  })

  it('lets a demo user connect only one Google Sheet', async () => {
    const sent: ExportTargetIn[] = []
    stubApi((url, init) => {
      if (url.pathname === '/api/auth/me') {
        return meResponse({
          ...testUser,
          role: 'demo',
          document_quota: { limit: 20, used: 0, remaining: 20 },
        })
      }
      if (url.pathname === '/api/export-targets/google-sheets-account') {
        return Response.json({ email: SA_EMAIL })
      }
      if (url.pathname !== '/api/export-targets') return undefined
      if (init.method === 'POST') {
        sent.push(bodyOf(init) as ExportTargetIn)
        return Response.json({ detail: 'spreadsheet_not_owned' }, { status: 422 })
      }
      return Response.json([])
    })
    renderApp('/settings')

    await userEvent.click(await screen.findByRole('button', { name: 'Add target' }))
    expect(screen.queryByRole('radio', { name: 'Webhook' })).not.toBeInTheDocument()
    expect(await screen.findByText(SA_EMAIL)).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Name'), 'Mine')
    await userEvent.type(screen.getByLabelText('Spreadsheet'), SPREADSHEET_ID)
    await userEvent.click(screen.getByRole('button', { name: 'Create' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'This spreadsheet is not owned by the Google account you signed in with.',
    )
    expect(sent[0]?.config.kind).toBe('google_sheets')
  })

  it('warns when Google Sheets is not configured on the server', async () => {
    stubApi((url) => {
      if (url.pathname === '/api/export-targets/google-sheets-account') {
        return Response.json({ email: null })
      }
      if (url.pathname === '/api/export-targets') return Response.json([])
      return undefined
    })
    renderApp('/settings')

    await userEvent.click(await screen.findByRole('button', { name: 'Add target' }))
    await userEvent.click(screen.getByRole('radio', { name: 'Google Sheets' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('GOOGLE_SERVICE_ACCOUNT_FILE')
  })
})

describe('Exports page', () => {
  it('filters by status through the URL and retries a failed job', async () => {
    let job = makeJob()
    const fetchMock = stubApi((url, init) => {
      if (url.pathname === '/api/exports') {
        const status = url.searchParams.get('status')
        const items = !status || status === job.status ? [job] : []
        return Response.json({ items, total: items.length })
      }
      if (url.pathname === `/api/exports/${JOB_ID}/retry` && init.method === 'POST') {
        job = { ...job, status: 'pending', completed_at: null }
        return new Response(null, { status: 202 })
      }
      return undefined
    })
    const { router } = renderApp('/exports')

    const row = (await screen.findByRole('link', { name: 'invoice-7.pdf' })).closest('tr')
    expect(row).not.toBeNull()
    expect(within(row as HTMLElement).getByText('HTTP 400')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Succeeded' }))
    expect(await screen.findByText('No exports with this status.')).toBeInTheDocument()
    expect(router.state.location.search).toEqual({ status: 'succeeded' })
    expect(fetchMock.mock.calls.some(([input]) => input.includes('status=succeeded'))).toBe(true)

    await userEvent.click(screen.getByRole('button', { name: 'All' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Retry' }))

    await waitFor(() => {
      expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
    })
    const table = screen.getByRole('table')
    expect(within(table).getByText('Pending')).toBeInTheDocument()
  })
})

describe('Approved invoices download', () => {
  function stubJobs(download: (url: URL) => Response) {
    return stubApi((url) => {
      if (url.pathname === '/api/exports') return Response.json({ items: [], total: 0 })
      if (url.pathname === '/api/exports/download') return download(url)
      return undefined
    })
  }

  it('downloads the chosen file for a date range', async () => {
    // jsdom has no object URLs.
    Object.assign(URL, { createObjectURL: () => 'blob:x', revokeObjectURL: vi.fn() })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    const requested: URL[] = []
    stubJobs((url) => {
      requested.push(url)
      return new Response('a,b', {
        headers: { 'content-disposition': 'attachment; filename="paperwise-x-lines.csv"' },
      })
    })
    renderApp('/exports')

    await userEvent.type(await screen.findByLabelText('Approved from'), '2026-11-01')
    await userEvent.type(screen.getByLabelText('Approved to'), '2026-11-30')
    await userEvent.click(screen.getByRole('button', { name: 'CSV: lines' }))

    await waitFor(() => {
      expect(click).toHaveBeenCalled()
    })
    const anchor = click.mock.contexts[0] as HTMLAnchorElement
    expect(anchor.download).toBe('paperwise-x-lines.csv')
    expect(requested[0]?.searchParams.get('format')).toBe('csv')
    expect(requested[0]?.searchParams.get('rows')).toBe('lines')
    expect(requested[0]?.searchParams.get('approved_before')).toBe(
      new Date(2026, 11, 1).toISOString(),
    )
  })

  it('asks to narrow the range when the file would be too large', async () => {
    stubJobs(() => Response.json({ detail: 'More than 5000 documents' }, { status: 422 }))
    renderApp('/exports')

    await userEvent.click(await screen.findByRole('button', { name: 'Excel (XLSX)' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Narrow the date range')
  })

  it('rejects a reversed date range without a request', async () => {
    const fetchMock = stubJobs(() => new Response('x'))
    renderApp('/exports')

    await userEvent.type(await screen.findByLabelText('Approved from'), '2026-11-30')
    await userEvent.type(screen.getByLabelText('Approved to'), '2026-11-01')
    await userEvent.click(screen.getByRole('button', { name: 'Excel (XLSX)' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('start date is after the end date')
    expect(fetchMock.mock.calls.some(([input]) => input.includes('/download'))).toBe(false)
  })
})
