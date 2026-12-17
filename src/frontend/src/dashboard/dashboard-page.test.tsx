import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { AnalyticsSummary } from '@/api/generated/model'
import { meResponse, stubApi, testUser } from '@/test/api'
import { renderApp } from '@/test/render'

function makeSummary(overrides: Partial<AnalyticsSummary> = {}): AnalyticsSummary {
  return {
    days: 30,
    totals: {
      finished: 4,
      approved: 3,
      auto_approved: 2,
      rejected: 1,
      stp_rate: 0.5,
      avg_corrections: 2,
      cost_total: '0.005',
      cost_avg: '0.0017',
      median_seconds_auto: 6,
      median_seconds_reviewed: 600,
    },
    daily: [
      { date: '2026-12-08', auto_approved: 1, reviewed: 0, rejected: 0 },
      { date: '2026-12-09', auto_approved: 1, reviewed: 1, rejected: 1 },
    ],
    top_issues: [{ rule_code: 'duplicate', count: 3 }],
    demo_daily: null,
    ...overrides,
  }
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe('Dashboard', () => {
  it('shows totals, volume and frequent issues', async () => {
    stubApi((url) =>
      url.pathname === '/api/analytics/summary' ? Response.json(makeSummary()) : undefined,
    )

    renderApp('/dashboard')

    expect(await screen.findByText('50%')).toBeInTheDocument()
    expect(screen.getByText('10 min')).toBeInTheDocument()
    expect(screen.getByText('$0.005')).toBeInTheDocument()
    expect(screen.getByText('Volume, STP rate, cost and time per document.')).toBeInTheDocument()
    expect(screen.getByText('Duplicate')).toBeInTheDocument()
    expect(screen.getByTitle(/2 Dec|Dec 9|9 Dec/)).toBeInTheDocument()
  })

  it('asks for the selected period in the local time zone', async () => {
    const fetchMock = stubApi((url) =>
      url.pathname === '/api/analytics/summary' ? Response.json(makeSummary()) : undefined,
    )

    renderApp('/dashboard')
    await screen.findByText('50%')
    await userEvent.click(screen.getByRole('button', { name: '90 days' }))

    const urls = fetchMock.mock.calls.map(([input]) => new URL(input, 'http://localhost'))
    const last = urls.filter((u) => u.pathname === '/api/analytics/summary').at(-1)
    expect(last?.searchParams.get('days')).toBe('90')
    expect(last?.searchParams.get('tz')).toBeTruthy()
  })

  it('explains an empty period', async () => {
    stubApi((url) =>
      url.pathname === '/api/analytics/summary'
        ? Response.json(
            makeSummary({
              totals: { ...makeSummary().totals, finished: 0, stp_rate: null },
              top_issues: [],
            }),
          )
        : undefined,
    )

    renderApp('/dashboard')

    expect(await screen.findByText(/No documents have been approved/)).toBeInTheDocument()
  })

  it('shows demo users their remaining documents and no costs', async () => {
    stubApi((url) => {
      if (url.pathname === '/api/auth/me') {
        return meResponse({
          ...testUser,
          role: 'demo',
          document_quota: { limit: 20, used: 3, remaining: 17 },
        })
      }
      if (url.pathname === '/api/analytics/summary') {
        return Response.json(
          makeSummary({
            totals: { ...makeSummary().totals, cost_total: null, cost_avg: null },
            demo_daily: null,
          }),
        )
      }
      return undefined
    })

    renderApp('/dashboard')

    expect(await screen.findByText('50%')).toBeInTheDocument()
    expect(screen.getByRole('meter', { name: 'Documents left' })).toHaveAttribute(
      'aria-valuenow',
      '17',
    )
    expect(screen.getByText('3 of 20 used')).toBeInTheDocument()
    expect(screen.queryByText('LLM cost')).not.toBeInTheDocument()
    expect(screen.queryByText('Cost per document')).not.toBeInTheDocument()
    expect(
      screen.queryByRole('meter', { name: 'Demo documents left today' }),
    ).not.toBeInTheDocument()
    expect(screen.getByText('Volume, STP rate and time per document.')).toBeInTheDocument()
  })

  it('shows staff how many demo documents are left today', async () => {
    stubApi((url) =>
      url.pathname === '/api/analytics/summary'
        ? Response.json(
            makeSummary({
              demo_daily: {
                limit: 200,
                used: 37,
                remaining: 163,
                resets_at: '2026-12-18T00:00:00Z',
              },
            }),
          )
        : undefined,
    )

    renderApp('/dashboard')

    expect(await screen.findByRole('meter', { name: 'Demo documents left today' })).toHaveAttribute(
      'aria-valuenow',
      '163',
    )
    expect(screen.getByText('37 of 200 used by all demo users')).toBeInTheDocument()
    expect(screen.getByText(/The limit resets at/)).toBeInTheDocument()
  })
})
