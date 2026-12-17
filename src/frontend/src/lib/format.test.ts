import { describe, expect, it } from 'vitest'
import { formatAmount } from '@/lib/format'

describe('formatAmount', () => {
  it('groups thousands and keeps two decimals', () => {
    expect(formatAmount('1234567.5', 'EUR', 'en')).toBe('1,234,567.50 EUR')
    expect(formatAmount('1234567.5', 'BYN', 'ru')).toBe('1 234 567,50 BYN')
  })

  it('handles missing values', () => {
    expect(formatAmount(null, 'EUR', 'en')).toBe('—')
    expect(formatAmount('12', null, 'en')).toBe('12.00')
  })
})
