import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { documentList, makeDocument, stubApi } from '@/test/api'
import { renderApp } from '@/test/render'

describe('documents page', () => {
  it('filters by status and paginates via the URL', async () => {
    const requests: URL[] = []
    stubApi((url) => {
      if (url.pathname !== '/api/documents') return undefined
      requests.push(url)
      const offset = Number(url.searchParams.get('offset'))
      return documentList(
        [makeDocument({ id: String(offset), filename: `doc-${String(offset)}.pdf` })],
        60,
      )
    })
    renderApp('/documents')

    expect(await screen.findByText('1–1 of 60')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()

    await userEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(await screen.findByText('doc-25.pdf')).toBeInTheDocument()
    expect(requests.at(-1)?.searchParams.get('offset')).toBe('25')

    await userEvent.click(screen.getByRole('button', { name: 'Needs review' }))
    await screen.findByText('doc-0.pdf')
    const last = requests.at(-1)
    expect(last?.searchParams.getAll('status')).toEqual(['needs_review'])
    expect(last?.searchParams.get('offset')).toBe('0')
    expect(screen.getByRole('button', { name: 'Needs review' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )

    await userEvent.click(screen.getByRole('button', { name: 'Failed' }))
    await screen.findByRole('button', { name: 'Failed', pressed: true })
    expect(requests.at(-1)?.searchParams.getAll('status')).toEqual(['needs_review', 'failed'])

    await userEvent.click(screen.getByRole('button', { name: 'All' }))
    await screen.findByRole('button', { name: 'All', pressed: true })
    expect(requests.at(-1)?.searchParams.has('status')).toBe(false)
  })

  it('reads the filter from the URL and ignores unknown statuses', async () => {
    const requests: URL[] = []
    stubApi((url) => {
      if (url.pathname !== '/api/documents') return undefined
      requests.push(url)
      return documentList([])
    })
    renderApp('/documents?status=%5B%22failed%22%2C%22bogus%22%5D')

    expect(await screen.findByText('No documents match the filters.')).toBeInTheDocument()
    expect(requests[0]?.searchParams.getAll('status')).toEqual(['failed'])
  })

  it('searches by file name and keeps other filters', async () => {
    const requests: URL[] = []
    stubApi((url) => {
      if (url.pathname !== '/api/documents') return undefined
      requests.push(url)
      return documentList([makeDocument({ doc_type: 'act' })])
    })
    const { router } = renderApp('/documents?source=email&page=3')

    expect(await screen.findByText('Act')).toBeInTheDocument()
    expect(requests[0]?.searchParams.get('offset')).toBe('50')

    await userEvent.type(screen.getByRole('searchbox'), ' march ')
    await vi.waitFor(() => {
      expect(requests.at(-1)?.searchParams.get('q')).toBe('march')
    })
    const last = requests.at(-1)
    expect(last?.searchParams.getAll('source')).toEqual(['email'])
    expect(last?.searchParams.get('offset')).toBe('0')
    expect(router.state.location.search).toEqual({ q: 'march', source: 'email' })
  })

  it('filters by type, counterparty and receipt dates, then resets', async () => {
    const supplier = '00000000-0000-0000-0000-0000000000cc'
    const requests: URL[] = []
    stubApi((url) => {
      if (url.pathname === '/api/counterparties') {
        return Response.json({
          items: [{ id: supplier, name: 'Paper Co', tax_id: null, aliases: [] }],
          total: 1,
        })
      }
      if (url.pathname !== '/api/documents') return undefined
      requests.push(url)
      return documentList([])
    })
    renderApp('/documents')

    await screen.findByRole('option', { name: 'Paper Co' })
    await userEvent.selectOptions(screen.getByLabelText('Type'), 'Contract')
    await userEvent.selectOptions(screen.getByLabelText('Counterparty'), 'Paper Co')
    await userEvent.type(screen.getByLabelText('Received from'), '2026-03-01')
    await userEvent.type(screen.getByLabelText('Received to'), '2026-03-31')

    await vi.waitFor(() => {
      expect(requests.at(-1)?.searchParams.has('received_before')).toBe(true)
    })
    const last = requests.at(-1)
    expect(last?.searchParams.getAll('doc_type')).toEqual(['contract'])
    expect(last?.searchParams.get('counterparty_id')).toBe(supplier)
    expect(last?.searchParams.get('received_from')).toBe(new Date(2026, 2, 1).toISOString())
    expect(last?.searchParams.get('received_before')).toBe(new Date(2026, 3, 1).toISOString())

    await userEvent.click(screen.getByRole('button', { name: 'Reset filters' }))
    await vi.waitFor(() => {
      expect([...(requests.at(-1)?.searchParams.keys() ?? [])].sort()).toEqual(['limit', 'offset'])
    })
    expect(screen.queryByRole('button', { name: 'Reset filters' })).not.toBeInTheDocument()
  })
})
