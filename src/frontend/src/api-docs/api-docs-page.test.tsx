import { screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { renderApp, stubHealth } from '@/test/render'

describe('API documentation', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('lists endpoints with ready-to-run examples for this server', async () => {
    stubHealth()
    renderApp('/developers')

    expect(await screen.findByRole('heading', { name: 'API documentation' })).toBeInTheDocument()
    expect(screen.getAllByText('/api/quota').length).toBeGreaterThan(0)
    expect(screen.getByText('/api/reviews/{review_id}/approve')).toBeInTheDocument()
    expect(
      screen.getByText(/curl -H "Authorization: Bearer \$PAPERWISE_KEY" -F file=@invoice\.pdf/),
    ).toHaveTextContent(`${window.location.origin}/api/documents`)
    expect(screen.getByRole('link', { name: /Swagger/ })).toHaveAttribute('href', '/api/docs')
  })
})
