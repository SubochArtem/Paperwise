import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import type { DocumentDetails, ExportJobOut, ExtractionOut, IssueOut } from '@/api/generated/model'
import { issuesReport, makeDocument, makeInvoice, makeReview, REVIEW_ID, stubApi } from '@/test/api'
import { renderApp } from '@/test/render'

const DOC_ID = '00000000-0000-0000-0000-000000000001'

function details(overrides: Partial<DocumentDetails> = {}): DocumentDetails {
  return {
    ...makeDocument({ status: 'needs_review', page_count: 2, doc_type: 'invoice' }),
    source: 'telegram',
    source_ref: '1:2',
    history: [
      { from_status: null, to_status: 'received', reason: null, at: '2026-12-01T10:00:00Z' },
      {
        from_status: 'validating',
        to_status: 'needs_review',
        reason: 'Totals do not match',
        at: '2026-12-01T10:00:05Z',
      },
    ],
    ...overrides,
  }
}

const job: ExportJobOut = {
  id: '00000000-0000-0000-0000-0000000000f9',
  document_id: DOC_ID,
  filename: 'invoice.pdf',
  target_id: '00000000-0000-0000-0000-0000000000e9',
  target_name: 'ERP',
  status: 'failed',
  attempts: 1,
  response_status: 500,
  error: 'HTTP 500',
  created_at: '2026-12-01T10:01:00Z',
  completed_at: '2026-12-01T10:01:02Z',
}

const EXTRACTION_ID = '00000000-0000-0000-0000-0000000000a1'

const extraction: ExtractionOut = {
  id: EXTRACTION_ID,
  document_id: DOC_ID,
  attempt: 2,
  doc_type: 'invoice',
  invoice: makeInvoice({ net_total: '120.00' }),
  contract: null,
  input_mode: 'text',
  model: 'deepseek-flash',
  prompt_version: 'documents-v6',
  tokens_in: 1200,
  tokens_cached: 0,
  tokens_out: 300,
  cost: '0.0006',
  latency_ms: 1840,
  error: null,
  created_at: '2026-12-01T10:00:03Z',
}

const totalsMismatch: IssueOut = {
  rule: 'net_total_mismatch',
  severity: 'error',
  field_path: 'net_total',
  message: 'Lines add up to 125.00, the document says 120.00',
  params: { expected: '125.00', actual: '120.00' },
}

interface StubOptions {
  review: boolean
  jobs: ExportJobOut[]
  found?: boolean
  status?: DocumentDetails['status']
  extraction?: ExtractionOut
  issues?: { extractionId: string; issues: IssueOut[] }
}

function stub(options: StubOptions) {
  return stubApi((url, init) => {
    if (url.pathname === `/api/documents/${DOC_ID}` && init.method === 'DELETE') {
      return new Response(null, { status: 204 })
    }
    if (url.pathname === `/api/documents/${DOC_ID}`) {
      return options.found === false
        ? Response.json({ detail: 'Document not found' }, { status: 404 })
        : Response.json(details(options.status ? { status: options.status } : {}))
    }
    if (url.pathname === '/api/documents') return Response.json({ items: [], total: 0 })
    if (url.pathname === `/api/documents/${DOC_ID}/review`) {
      return options.review
        ? Response.json(makeReview())
        : Response.json({ detail: 'No review' }, { status: 404 })
    }
    if (url.pathname === `/api/documents/${DOC_ID}/extraction`) {
      return options.extraction
        ? Response.json(options.extraction)
        : Response.json({ detail: 'No extraction' }, { status: 404 })
    }
    if (url.pathname === `/api/documents/${DOC_ID}/issues`) {
      if (!options.issues) return Response.json({ detail: 'Not validated' }, { status: 404 })
      return issuesReport(options.issues.issues, options.issues.extractionId)
    }
    if (url.pathname === '/api/exports') {
      return Response.json({ items: options.jobs, total: options.jobs.length })
    }
    return undefined
  })
}

describe('Document page', () => {
  it('shows the file, history, review link and exports', async () => {
    stub({ review: true, jobs: [job] })
    renderApp(`/documents/${DOC_ID}`)

    expect(await screen.findByRole('heading', { name: 'invoice.pdf' })).toBeInTheDocument()
    expect(screen.getByText('Telegram')).toBeInTheDocument()
    expect(screen.getByText('Totals do not match')).toBeInTheDocument()
    expect(document.querySelector('iframe')).toHaveAttribute(
      'src',
      `/api/documents/${DOC_ID}/file#view=FitH&navpanes=0`,
    )
    expect(await screen.findByRole('link', { name: 'Open review' })).toHaveAttribute(
      'href',
      `/review/${REVIEW_ID}`,
    )
    const heading = await screen.findByRole('heading', { name: 'Exports' })
    const exports = within(heading.parentElement ?? document.body)
    expect(exports.getByText('ERP')).toBeInTheDocument()
    expect(exports.getByText('HTTP 500')).toBeInTheDocument()
  })

  it('works without a review or exports', async () => {
    stub({ review: false, jobs: [] })
    renderApp(`/documents/${DOC_ID}`)

    expect(await screen.findByRole('heading', { name: 'invoice.pdf' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Open review' })).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Exports' })).not.toBeInTheDocument()
  })

  it('shows the extraction, extracted fields and validation issues', async () => {
    stub({
      review: false,
      jobs: [],
      extraction,
      issues: { extractionId: EXTRACTION_ID, issues: [totalsMismatch] },
    })
    renderApp(`/documents/${DOC_ID}`)

    expect(await screen.findByText('documents-v6')).toBeInTheDocument()
    expect(screen.getByText('deepseek-flash')).toBeInTheDocument()
    expect(screen.getByText('Text layer')).toBeInTheDocument()
    expect(screen.getByText('1200 in / 300 out')).toBeInTheDocument()
    expect(screen.getByText('1.8 s')).toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: 'Validation issues' })).toBeInTheDocument()
    expect(
      screen.getByText('Sum of line net amounts is 125.00, the document says 120.00.'),
    ).toBeInTheDocument()
    expect(screen.getByDisplayValue('INV-7')).toHaveAttribute('readonly')
    expect(screen.getByDisplayValue('120.00')).toHaveAttribute('aria-invalid', 'true')
  })

  it('hides issues of an older extraction', async () => {
    stub({
      review: false,
      jobs: [],
      extraction,
      issues: { extractionId: 'old', issues: [totalsMismatch] },
    })
    renderApp(`/documents/${DOC_ID}`)

    expect(await screen.findByDisplayValue('INV-7')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Validation issues' })).not.toBeInTheDocument()
  })

  it('shows a failed extraction without fields', async () => {
    stub({
      review: false,
      jobs: [],
      extraction: { ...extraction, invoice: null, doc_type: null, error: 'LLM timed out' },
    })
    renderApp(`/documents/${DOC_ID}`)

    expect(await screen.findByText('LLM timed out')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Extracted data' })).not.toBeInTheDocument()
  })

  it('deletes an approved document after a confirmation that warns about exports', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
    const fetchMock = stub({ review: false, jobs: [], status: 'approved' })
    const { router } = renderApp(`/documents/${DOC_ID}`)

    await userEvent.click(await screen.findByRole('button', { name: 'Delete' }))

    expect(confirm).toHaveBeenCalledWith(expect.stringContaining('data sent to export targets'))
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/documents')
    })
    expect(fetchMock).toHaveBeenCalledWith(
      `/api/documents/${DOC_ID}`,
      expect.objectContaining({ method: 'DELETE' }),
    )
  })

  it('keeps the document when the confirmation is cancelled', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    const fetchMock = stub({ review: false, jobs: [], status: 'failed' })
    renderApp(`/documents/${DOC_ID}`)

    await userEvent.click(await screen.findByRole('button', { name: 'Delete' }))

    const methods = fetchMock.mock.calls.map(([, init]) => init?.method ?? 'GET')
    expect(methods).not.toContain('DELETE')
  })

  it('does not offer deletion while the document is processed', async () => {
    stub({ review: false, jobs: [], status: 'extracting' })
    renderApp(`/documents/${DOC_ID}`)

    expect(await screen.findByRole('button', { name: 'Delete' })).toBeDisabled()
  })

  it('reports a missing document', async () => {
    stub({ review: false, jobs: [], found: false })
    renderApp(`/documents/${DOC_ID}`)

    expect(await screen.findByText('Document not found.')).toBeInTheDocument()
  })
})
