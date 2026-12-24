import { vi } from 'vitest'
import type {
  Me,
  DocumentList,
  DocumentSummary,
  InvoiceOutput,
  IssueOut,
  ReviewDetail,
  ReviewList,
  ReviewSummary,
  PackageList,
  QuotaStatus,
  ValidationReport,
} from '@/api/generated/model'

type Handler = (url: URL, init: RequestInit) => Response | undefined

export const testUser: Me = {
  id: '00000000-0000-0000-0000-0000000000aa',
  email: 'anna@example.com',
  role: 'reviewer',
  document_quota: null,
}

export const demoUser: Me = {
  ...testUser,
  role: 'demo',
  document_quota: { limit: 20, used: 0, remaining: 20 },
}

export function makeQuota({ limit = 20, used = 0, purchased = 0 } = {}): QuotaStatus {
  return { unlimited: false, limit, used, purchased, remaining: limit - used + purchased }
}

export function packageList(enabled = false): Response {
  return Response.json({
    items: [
      { code: 'starter', price_usd: '5.00', documents: 400 },
      { code: 'pro', price_usd: '20.00', documents: 2000 },
      { code: 'business', price_usd: '50.00', documents: 6000 },
    ],
    purchases_enabled: enabled,
    support_email: 'help@example.com',
  } satisfies PackageList)
}

export const telegramDisabled = { enabled: false, bot_username: null, link: null }

// Every stub answers /api/auth/me with testUser (/api/telegram with a disabled bot,
// /api/auth/options without Google, /api/quota unused, purchases off, /api/api-keys and /api/counterparties empty) unless
// the handler handles it first.
export function meResponse(user: Me | null = testUser): Response {
  return user
    ? Response.json(user)
    : Response.json({ detail: 'Not authenticated' }, { status: 401 })
}

// Routes fetch calls by method + path; unmatched requests fail loudly.
export function stubApi(handler: Handler) {
  const fetchMock = vi.fn((input: string, init: RequestInit = {}) => {
    const url = new URL(input, 'http://localhost')
    if (url.pathname === '/api/health') return Promise.resolve(Response.json({ status: 'ok' }))
    const response = handler(url, init) ?? defaultResponse(url, init)
    if (!response) throw new Error(`Unexpected request: ${init.method ?? 'GET'} ${input}`)
    return Promise.resolve(response)
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function defaultResponse(url: URL, init: RequestInit): Response | undefined {
  if (url.pathname === '/api/auth/me') return meResponse()
  if (url.pathname === '/api/telegram') return Response.json(telegramDisabled)
  if (url.pathname === '/api/auth/options') return Response.json({ google: false })
  if (url.pathname === '/api/quota') return Response.json(makeQuota())
  if (url.pathname === '/api/billing/packages') return packageList()
  if (url.pathname === '/api/api-keys' && (init.method ?? 'GET') === 'GET') return Response.json([])
  if (url.pathname === '/api/counterparties' && (init.method ?? 'GET') === 'GET')
    return Response.json({ items: [], total: 0 })
  return undefined
}

export function makeDocument(overrides: Partial<DocumentSummary> = {}): DocumentSummary {
  return {
    id: '00000000-0000-0000-0000-000000000001',
    filename: 'invoice.pdf',
    mime_type: 'application/pdf',
    size_bytes: 2048,
    page_count: null,
    doc_type: null,
    status: 'received',
    source: 'upload',
    created_at: '2026-12-01T10:00:00Z',
    updated_at: '2026-12-01T10:00:00Z',
    ...overrides,
  }
}

export function documentList(items: DocumentSummary[], total = items.length): Response {
  return Response.json({ items, total } satisfies DocumentList)
}

export const REVIEW_ID = '00000000-0000-0000-0000-0000000000b1'

export function makeInvoice(overrides: Partial<InvoiceOutput> = {}): InvoiceOutput {
  return {
    number: 'INV-7',
    issue_date: '2026-11-30',
    due_date: null,
    contract_number: null,
    contract_date: null,
    currency: 'BYN',
    supplier: { name: 'Paper Yard', tax_id: '190000001', address: null, bank_account: null },
    buyer: { name: 'Acme', tax_id: null, address: null, bank_account: null },
    lines: [
      {
        description: 'Paper A4',
        quantity: '10',
        unit: 'pack',
        unit_price: '12.50',
        net_amount: '125.00',
        vat_rate: '20',
        vat_amount: '25.00',
        gross_amount: '150.00',
      },
    ],
    net_total: '125.00',
    vat_total: '25.00',
    gross_total: '150.00',
    ...overrides,
  }
}

export function makeReview(overrides: Partial<ReviewDetail> = {}): ReviewDetail {
  return {
    id: REVIEW_ID,
    document_id: '00000000-0000-0000-0000-000000000001',
    status: 'pending',
    created_at: '2026-12-01T10:00:00Z',
    completed_at: null,
    completed_by: null,
    filename: 'invoice.pdf',
    supplier_name: 'Paper Yard',
    invoice_number: 'INV-7',
    currency: 'BYN',
    gross_total: '150.00',
    extraction_id: '00000000-0000-0000-0000-0000000000e1',
    validation_run_id: '00000000-0000-0000-0000-0000000000f1',
    contract_analysis_id: null,
    counterparty_id: null,
    mime_type: 'application/pdf',
    document_status: 'needs_review',
    doc_type: 'invoice',
    extracted: makeInvoice(),
    approved: null,
    extracted_contract: null,
    approved_contract: null,
    corrections: [],
    rejection_reason: null,
    ...overrides,
  }
}

export function reviewList(items: ReviewSummary[], total = items.length): Response {
  return Response.json({ items, total } satisfies ReviewList)
}

export function issuesReport(
  issues: IssueOut[],
  extractionId = '00000000-0000-0000-0000-0000000000e1',
): Response {
  return Response.json({
    validation_run_id: '00000000-0000-0000-0000-0000000000f1',
    extraction_id: extractionId,
    decision: 'review',
    created_at: '2026-12-01T10:00:00Z',
    issues,
  } satisfies ValidationReport)
}
