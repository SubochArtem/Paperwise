export function formatAmount(
  amount: string | null | undefined,
  currency: string | null | undefined,
  language: string,
): string {
  if (!amount) return '—'
  const value = Number(amount)
  const text = Number.isFinite(value)
    ? value.toLocaleString(language, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : amount
  return currency ? `${text} ${currency}` : text
}
