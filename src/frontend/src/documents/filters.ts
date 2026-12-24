import {
  DocType,
  DocumentSource,
  DocumentStatus,
  type ListDocumentsParams,
} from '@/api/generated/model'

export const statuses = Object.values(DocumentStatus)
export const sources = Object.values(DocumentSource)
export const docTypes = Object.values(DocType)

export interface DocumentsSearch {
  q?: string
  status?: DocumentStatus[]
  source?: DocumentSource
  type?: DocType
  counterparty?: string
  from?: string
  to?: string
  page?: number
}

export type FilterKey = Exclude<keyof DocumentsSearch, 'page' | 'status'>

const DATE = /^\d{4}-\d{2}-\d{2}$/
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

function oneOf<T extends string>(options: readonly T[], value: unknown): T | undefined {
  return options.find((option) => option === value)
}

function text(value: unknown, pattern?: RegExp): string | undefined {
  if (typeof value !== 'string') return undefined
  const trimmed = value.trim()
  return trimmed && (!pattern || pattern.test(trimmed)) ? trimmed : undefined
}

export function validateSearch(search: Record<string, unknown>): DocumentsSearch {
  const raw: unknown[] = Array.isArray(search.status) ? search.status : [search.status]
  const status = statuses.filter((s) => raw.includes(s))
  const page = Number(search.page)
  return {
    q: text(search.q),
    status: status.length > 0 ? status : undefined,
    source: oneOf(sources, search.source),
    type: oneOf(docTypes, search.type),
    counterparty: text(search.counterparty, UUID),
    from: text(search.from, DATE),
    to: text(search.to, DATE),
    page: Number.isInteger(page) && page > 1 ? page : undefined,
  }
}

export function hasFilters(search: DocumentsSearch): boolean {
  return Boolean(
    search.q ??
    search.status ??
    search.source ??
    search.type ??
    search.counterparty ??
    search.from ??
    search.to,
  )
}

// Dates are days in the user's time zone; the "to" day is included.
function startOfDay(date: string, plusDays = 0): string {
  const day = new Date(`${date}T00:00:00`)
  day.setDate(day.getDate() + plusDays)
  return day.toISOString()
}

export function toListParams(
  search: DocumentsSearch,
  limit: number,
  offset: number,
): ListDocumentsParams {
  return {
    q: search.q,
    status: search.status,
    source: search.source && [search.source],
    doc_type: search.type && [search.type],
    counterparty_id: search.counterparty,
    received_from: search.from && startOfDay(search.from),
    received_before: search.to && startOfDay(search.to, 1),
    limit,
    offset,
  }
}
