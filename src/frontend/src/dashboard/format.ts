export function formatDuration(seconds: number | null, language: string): string {
  if (seconds === null) return '—'
  const [value, unit] =
    seconds < 90
      ? [seconds, 'second']
      : seconds < 5400
        ? [seconds / 60, 'minute']
        : seconds < 129600
          ? [seconds / 3600, 'hour']
          : [seconds / 86400, 'day']
  return new Intl.NumberFormat(language, {
    style: 'unit',
    unit,
    unitDisplay: 'short',
    maximumFractionDigits: value < 10 && unit !== 'second' ? 1 : 0,
  }).format(value)
}

export function formatPercent(rate: number | null, language: string): string {
  if (rate === null) return '—'
  return new Intl.NumberFormat(language, { style: 'percent', maximumFractionDigits: 0 }).format(
    rate,
  )
}

// Costs are USD and tiny per document, so keep up to 4 decimals; the string is parsed for display only.
export function formatCost(cost: string | null, language: string): string {
  if (cost === null) return '—'
  return new Intl.NumberFormat(language, {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  }).format(Number(cost))
}

export function formatDay(isoDate: string, language: string): string {
  return new Intl.DateTimeFormat(language, {
    day: 'numeric',
    month: 'short',
    timeZone: 'UTC',
  }).format(new Date(`${isoDate}T00:00:00Z`))
}

export function formatTime(isoDateTime: string, language: string): string {
  return new Intl.DateTimeFormat(language, { hour: '2-digit', minute: '2-digit' }).format(
    new Date(isoDateTime),
  )
}
