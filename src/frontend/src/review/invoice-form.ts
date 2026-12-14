import type { InvoiceInput, InvoiceLineOutput, InvoiceOutput, Party } from '@/api/generated/model'

export const partyFields = ['name', 'tax_id', 'address', 'bank_account'] as const
export const headerFields = [
  'number',
  'issue_date',
  'due_date',
  'currency',
  'contract_number',
  'contract_date',
] as const
export const totalFields = ['net_total', 'vat_total', 'gross_total'] as const
export const lineFields = [
  'description',
  'quantity',
  'unit',
  'unit_price',
  'net_amount',
  'vat_rate',
  'vat_amount',
  'gross_amount',
] as const

export type PartyField = (typeof partyFields)[number]
export type HeaderField = (typeof headerFields)[number]
export type TotalField = (typeof totalFields)[number]
export type LineField = (typeof lineFields)[number]

export type PartyForm = Record<PartyField, string>
export type LineForm = Record<LineField, string> & { key: number }

export type InvoiceForm = Record<HeaderField | TotalField, string> & {
  supplier: PartyForm
  buyer: PartyForm
  lines: LineForm[]
}

export function fieldId(path: string): string {
  return `field-${path}`
}

let nextLineKey = 0

export function emptyLine(): LineForm {
  nextLineKey += 1
  return { key: nextLineKey, ...mapFields(lineFields, () => '') }
}

export function toForm(invoice: InvoiceOutput | null | undefined): InvoiceForm {
  const source = invoice ?? {}
  return {
    ...mapFields(headerFields, (f) => source[f] ?? ''),
    ...mapFields(totalFields, (f) => source[f] ?? ''),
    supplier: toPartyForm(source.supplier),
    buyer: toPartyForm(source.buyer),
    lines: (source.lines ?? []).map(toLineForm),
  }
}

// Blank strings become null: the backend parses amounts and dates and rejects "".
export function toInput(form: InvoiceForm): InvoiceInput {
  return {
    ...mapFields(headerFields, (f) => orNull(form[f])),
    ...mapFields(totalFields, (f) => orNull(form[f])),
    supplier: toParty(form.supplier),
    buyer: toParty(form.buyer),
    lines: form.lines.map((line) => mapFields(lineFields, (f) => orNull(line[f]))),
  }
}

// Paths follow the backend (`supplier.tax_id`, `lines[0].net_amount`).
export function fieldValue(form: InvoiceForm, path: string): string | undefined {
  const line = /^lines\[(\d+)\]\.(\w+)$/.exec(path)
  if (line) {
    const item = form.lines[Number(line[1])]
    return item ? (item as Record<string, string | number>)[line[2] ?? '']?.toString() : undefined
  }
  const [head, tail] = path.split('.')
  if (head === 'supplier' || head === 'buyer') {
    return tail ? form[head][tail as PartyField] : undefined
  }
  return (form as unknown as Record<string, string | undefined>)[path]
}

export function isChanged(original: InvoiceForm, form: InvoiceForm, path: string): boolean {
  return (fieldValue(original, path) ?? '').trim() !== (fieldValue(form, path) ?? '').trim()
}

// Issues on a whole group (`supplier`, `lines[0]`) point at the group's first field.
export function fieldPathOf(issuePath: string): string {
  if (issuePath === 'supplier' || issuePath === 'buyer') return `${issuePath}.name`
  if (/^lines\[\d+\]$/.test(issuePath)) return `${issuePath}.description`
  return issuePath
}

export function pathMatches(issuePath: string | null, fieldPath: string): boolean {
  return issuePath !== null && fieldPathOf(issuePath) === fieldPath
}

// FastAPI 422 `loc`: ["body", "invoice", "lines", 0, "net_amount"] → "lines[0].net_amount".
export function pathFromLoc(loc: readonly (string | number)[]): string | null {
  if (loc[0] !== 'body' || loc[1] !== 'invoice') return null
  return loc
    .slice(2)
    .reduce<string>(
      (path, part) =>
        typeof part === 'number' ? `${path}[${String(part)}]` : path ? `${path}.${part}` : part,
      '',
    )
}

function toPartyForm(party: Party | undefined): PartyForm {
  return mapFields(partyFields, (f) => party?.[f] ?? '')
}

function toLineForm(line: InvoiceLineOutput): LineForm {
  return { ...emptyLine(), ...mapFields(lineFields, (f) => line[f] ?? '') }
}

function toParty(party: PartyForm): Party {
  return mapFields(partyFields, (f) => orNull(party[f]))
}

function orNull(value: string): string | null {
  return value.trim() === '' ? null : value
}

function mapFields<K extends string, V>(keys: readonly K[], value: (key: K) => V): Record<K, V> {
  return Object.fromEntries(keys.map((k) => [k, value(k)])) as Record<K, V>
}
