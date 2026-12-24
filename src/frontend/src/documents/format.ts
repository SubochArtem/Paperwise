import type { TFunction } from 'i18next'
import { DocType } from '@/api/generated/model'

const units = ['byte', 'kilobyte', 'megabyte', 'gigabyte'] as const

export function formatFileSize(bytes: number, language: string): string {
  let value = bytes
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit += 1
  }
  return new Intl.NumberFormat(language, {
    style: 'unit',
    unit: units[unit],
    unitDisplay: unit === 0 ? 'narrow' : 'short',
    maximumFractionDigits: unit === 0 ? 0 : 1,
  }).format(value)
}

export function formatDateTime(iso: string, language: string): string {
  return new Intl.DateTimeFormat(language, { dateStyle: 'medium', timeStyle: 'short' }).format(
    new Date(iso),
  )
}

const docTypes: readonly string[] = Object.values(DocType)

export function docTypeLabel(t: TFunction, docType: string): string {
  return docTypes.includes(docType) ? t(`documents.docType.${docType as DocType}`) : docType
}
