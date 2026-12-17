import { describe, expect, it } from 'vitest'
import type { ExportTargetOut } from '@/api/generated/model'
import { ApiError } from '@/api/client'
import {
  initialValues,
  isComplete,
  saveErrorOf,
  toExportTargetIn,
  withEnabled,
} from '@/export/form'

const target: ExportTargetOut = {
  id: '00000000-0000-0000-0000-0000000000e1',
  name: 'ERP',
  enabled: true,
  config: { kind: 'webhook', url: 'https://erp.example.com/hook', has_secret: true },
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
}

describe('toExportTargetIn', () => {
  it('omits a blank secret so the stored one is kept', () => {
    const body = toExportTargetIn({ ...initialValues(target), name: ' ERP 2 ' })
    expect(body).toEqual({
      name: 'ERP 2',
      enabled: true,
      config: { kind: 'webhook', url: 'https://erp.example.com/hook' },
    })
    expect('secret' in body.config).toBe(false)
  })

  it('sends a typed secret and null to remove it', () => {
    expect(toExportTargetIn({ ...initialValues(target), secret: ' s3cret ' }).config).toMatchObject(
      { secret: 's3cret' },
    )
    expect(
      toExportTargetIn({ ...initialValues(target), secret: 'ignored', removeSecret: true }).config,
    ).toMatchObject({ secret: null })
  })
})

describe('withEnabled', () => {
  it('resends the target without touching the secret', () => {
    expect(withEnabled(target, false)).toEqual({
      name: 'ERP',
      enabled: false,
      config: { kind: 'webhook', url: 'https://erp.example.com/hook' },
    })
  })
})

const sheetsTarget: ExportTargetOut = {
  ...target,
  config: {
    kind: 'google_sheets',
    spreadsheet_id: 'sheet-id-0000000000000000',
    invoices_sheet: 'Счета',
    lines_sheet: null,
  },
}

describe('Google Sheets targets', () => {
  it('round-trips the stored config and sends a blank lines sheet as null', () => {
    const values = initialValues(sheetsTarget)
    expect(values).toMatchObject({ kind: 'google_sheets', invoicesSheet: 'Счета', linesSheet: '' })
    expect(toExportTargetIn({ ...values, linesSheet: '  ' }).config).toEqual({
      kind: 'google_sheets',
      spreadsheet_id: 'sheet-id-0000000000000000',
      invoices_sheet: 'Счета',
      lines_sheet: null,
    })
    expect(withEnabled(sheetsTarget, false).config).toEqual(toExportTargetIn(values).config)
  })

  it('requires a spreadsheet and an invoices sheet', () => {
    const values = { ...initialValues(), kind: 'google_sheets' as const, name: 'S' }
    expect(values.invoicesSheet).toBe('Invoices')
    expect(isComplete(values)).toBe(false)
    expect(isComplete({ ...values, spreadsheet: 'id' })).toBe(true)
    expect(isComplete({ ...values, spreadsheet: 'id', invoicesSheet: ' ' })).toBe(false)
  })
})

describe('saveErrorOf', () => {
  it('tells a private webhook URL apart from other validation errors', () => {
    expect(saveErrorOf(new ApiError(422, { detail: 'webhook_url_not_public' }))).toBe('privateUrl')
    expect(saveErrorOf(new ApiError(422, { detail: 'spreadsheet_not_owned' }))).toBe(
      'spreadsheetNotOwned',
    )
    expect(saveErrorOf(new ApiError(503, { detail: 'spreadsheet_check_failed' }))).toBe(
      'spreadsheetCheckFailed',
    )
    expect(saveErrorOf(new ApiError(422, { detail: [] }))).toBe('invalid')
    expect(saveErrorOf(new ApiError(500, null))).toBe('failed')
  })
})
