import { describe, expect, it } from 'vitest'
import i18n from '@/i18n'
import { isChanged, pathFromLoc, pathMatches, toForm, toInput } from '@/review/invoice-form'
import { fieldLabel, issueText } from '@/review/labels'
import { makeInvoice } from '@/test/api'

describe('invoice form', () => {
  it('round-trips an invoice and turns blank fields into null', () => {
    const form = toForm(makeInvoice())
    form.number = '  '
    form.supplier.address = 'Minsk'
    const lines = form.lines.map((line) => ({ ...line, quantity: '' }))

    const input = toInput({ ...form, lines })

    expect(input.number).toBeNull()
    expect(input.issue_date).toBe('2026-11-30')
    expect(input.supplier).toEqual({
      name: 'Paper Yard',
      tax_id: '190000001',
      address: 'Minsk',
      bank_account: null,
    })
    expect(input.lines).toEqual([
      {
        description: 'Paper A4',
        quantity: null,
        unit: 'pack',
        unit_price: '12.50',
        net_amount: '125.00',
        vat_rate: '20',
        vat_amount: '25.00',
        gross_amount: '150.00',
      },
    ])
    expect(input.gross_total).toBe('150.00')
  })

  it('keeps the contract reference', () => {
    const form = toForm(makeInvoice({ contract_number: '17/2026', contract_date: '2026-01-10' }))

    const input = toInput({ ...form, contract_date: '' })

    expect(input.contract_number).toBe('17/2026')
    expect(input.contract_date).toBeNull()
  })

  it('builds an empty form from a missing invoice', () => {
    const form = toForm(null)
    expect(form.lines).toEqual([])
    expect(form.supplier.name).toBe('')
    expect(toInput(form).gross_total).toBeNull()
  })

  it('detects changed fields by path, ignoring surrounding spaces', () => {
    const original = toForm(makeInvoice())
    const form = toForm(makeInvoice())
    form.supplier.name = 'Paper Yard '
    form.lines = form.lines.map((line) => ({ ...line, net_amount: '120.00' }))

    expect(isChanged(original, form, 'supplier.name')).toBe(false)
    expect(isChanged(original, form, 'lines[0].net_amount')).toBe(true)
    expect(isChanged(original, form, 'lines[0].vat_amount')).toBe(false)
  })

  it('matches issue paths to fields, groups to their first field', () => {
    expect(pathMatches('supplier.tax_id', 'supplier.tax_id')).toBe(true)
    expect(pathMatches('supplier', 'supplier.name')).toBe(true)
    expect(pathMatches('supplier', 'supplier.tax_id')).toBe(false)
    expect(pathMatches('lines[0]', 'lines[0].description')).toBe(true)
    expect(pathMatches('lines[0]', 'lines[0].quantity')).toBe(false)
    expect(pathMatches('lines[1]', 'lines[10].quantity')).toBe(false)
    expect(pathMatches('net_total', 'net_total_x')).toBe(false)
    expect(pathMatches(null, 'number')).toBe(false)
  })

  it('maps FastAPI error locations to field paths', () => {
    expect(pathFromLoc(['body', 'invoice', 'lines', 0, 'net_amount'])).toBe('lines[0].net_amount')
    expect(pathFromLoc(['body', 'invoice', 'gross_total'])).toBe('gross_total')
    expect(pathFromLoc(['body', 'counterparty_id'])).toBeNull()
  })
})

describe('labels', () => {
  const t = i18n.t.bind(i18n)

  it('names fields by path', () => {
    expect(fieldLabel(t, 'lines[1].vat_amount')).toBe('Line 2 · VAT')
    expect(fieldLabel(t, 'lines[0]')).toBe('Line 1')
    expect(fieldLabel(t, 'supplier.tax_id')).toBe('Supplier · Tax ID')
    expect(fieldLabel(t, 'supplier')).toBe('Supplier')
    expect(fieldLabel(t, 'gross_total')).toBe('Total')
    expect(fieldLabel(t, 'something.else')).toBe('something.else')
  })

  it('translates issues with their params', async () => {
    const issue = {
      rule: 'line_net_mismatch',
      severity: 'error',
      field_path: 'lines[0].net_amount',
      message: 'Line 1: quantity x unit price is 125.00, the document says 120.00',
      params: { expected: '125.00', actual: '120.00' },
    } as const
    expect(issueText(t, issue)).toBe('Quantity × unit price is 125.00, the document says 120.00.')
    expect(
      issueText(t, {
        ...issue,
        rule: 'missing_field',
        field_path: 'lines',
        params: {},
      }),
    ).toBe('The invoice has no line items.')
    expect(
      issueText(t, {
        ...issue,
        rule: 'unknown_counterparty',
        params: { name: '', tax_id: '190000001' },
      }),
    ).toBe('Supplier 190000001 is not in the counterparty registry.')

    await i18n.changeLanguage('ru')
    expect(issueText(t, { ...issue, rule: 'no_amount_limit', params: { currency: '' } })).toBe(
      'Валюта не указана, порог автоодобрения применить нельзя.',
    )
  })
})
