import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { OrderOut } from '@/api/generated/model'
import { openPaymentPage } from '@/billing/payment-page'
import { demoUser, makeQuota, meResponse, packageList, stubApi } from '@/test/api'
import { renderApp } from '@/test/render'

vi.mock('@/billing/payment-page', () => ({ openPaymentPage: vi.fn() }))

const PAY_URL = 'https://nowpayments.io/payment/?iid=1'

function makeOrder(overrides: Partial<OrderOut> = {}): OrderOut {
  return {
    id: '00000000-0000-0000-0000-0000000000d1',
    package: 'pro',
    price_usd: '20.00',
    paid_usd: '0.00',
    documents: 2000,
    status: 'pending',
    payment_url: PAY_URL,
    created_at: '2026-12-01T10:00:00Z',
    paid_at: null,
    ...overrides,
  }
}

function stubBilling(orders: OrderOut[], create?: () => Response, enabled = true) {
  return stubApi((url, init) => {
    if (url.pathname === '/api/auth/me') return meResponse(demoUser)
    if (url.pathname === '/api/quota') return Response.json(makeQuota({ used: 3, purchased: 400 }))
    if (url.pathname === '/api/billing/packages') return packageList(enabled)
    if (url.pathname !== '/api/billing/orders') return undefined
    if (init.method === 'POST') return create?.()
    return Response.json({ items: orders, total: orders.length })
  })
}

describe('billing page', () => {
  beforeEach(() => {
    vi.mocked(openPaymentPage).mockClear()
  })

  it('shows the balance and the packages, and sends the buyer to the payment page', async () => {
    const fetchMock = stubBilling([], () => Response.json(makeOrder(), { status: 201 }))
    renderApp('/billing')

    expect(await screen.findByText('417')).toBeInTheDocument()
    expect(screen.getByText('17 free and 400 purchased')).toBeInTheDocument()
    expect(await screen.findByText('$0.01 per document')).toBeInTheDocument()
    expect(screen.getByText(/cannot be paid in USDT on the TRC20 network/)).toBeInTheDocument()
    expect(screen.getByText('No orders yet.')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Buy 2,000 documents for $20.00' }))

    await waitFor(() => {
      expect(openPaymentPage).toHaveBeenCalledWith(PAY_URL)
    })
    const post = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST')
    expect(post?.[1]?.body).toBe(JSON.stringify({ package: 'pro' }))
  })

  it('lists orders with a payment link only while they wait for payment', async () => {
    stubBilling([
      makeOrder(),
      makeOrder({ id: 'd2', status: 'paid', paid_usd: '20.00' }),
      makeOrder({ id: 'd3', status: 'underpaid', paid_usd: '15.00' }),
    ])
    renderApp('/billing')

    expect(await screen.findByRole('link', { name: 'Pay' })).toHaveAttribute('href', PAY_URL)
    expect(screen.getByText('Paid')).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: 'help@example.com' })).toHaveAttribute(
      'href',
      'mailto:help@example.com',
    )
    expect(screen.getByText(/Received \$15\.00 of \$20\.00.*d3/)).toBeInTheDocument()
  })

  it.each([
    [429, 'Too many orders. Try again in an hour.'],
    [502, 'Could not create the payment. Try again later.'],
  ])('explains a refused order (%i)', async (status, message) => {
    stubBilling([], () => Response.json({ detail: 'x' }, { status }))
    renderApp('/billing')

    await userEvent.click(
      await screen.findByRole('button', { name: 'Buy 400 documents for $5.00' }),
    )

    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(openPaymentPage).not.toHaveBeenCalled()
  })

  it('offers nothing to buy while purchases are off', async () => {
    stubBilling([], undefined, false)
    renderApp('/billing')

    expect(await screen.findByText('Purchases are not available yet.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Buy 400 documents for $5.00' })).toBeDisabled()
    expect(screen.queryByRole('link', { name: 'Billing' })).not.toBeInTheDocument()
  })

  it('is in the menu of users who can buy', async () => {
    stubBilling([])
    renderApp('/billing')
    expect(await screen.findByRole('link', { name: 'Billing' })).toBeInTheDocument()
  })

  it('tells staff they have no limit', async () => {
    stubApi(() => undefined)
    renderApp('/billing')
    expect(await screen.findByText('Your account has no document limit.')).toBeInTheDocument()
  })
})
