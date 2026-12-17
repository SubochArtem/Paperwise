import { ApiError } from '@/api/client'
import type { ExportTargetIn, ExportTargetOut, WebhookConfigIn } from '@/api/generated/model'

export type TargetKind = ExportTargetOut['config']['kind']

export const targetKinds: TargetKind[] = ['webhook', 'google_sheets']

export const DEFAULT_INVOICES_SHEET = 'Invoices'

export interface TargetFormValues {
  kind: TargetKind
  name: string
  enabled: boolean
  url: string
  secret: string
  removeSecret: boolean
  spreadsheet: string
  invoicesSheet: string
  linesSheet: string
}

export function initialValues(
  target?: ExportTargetOut,
  defaultKind: TargetKind = 'webhook',
): TargetFormValues {
  const config = target?.config
  return {
    kind: config?.kind ?? defaultKind,
    name: target?.name ?? '',
    enabled: target?.enabled ?? true,
    url: config?.kind === 'webhook' ? config.url : '',
    secret: '',
    removeSecret: false,
    spreadsheet: config?.kind === 'google_sheets' ? config.spreadsheet_id : '',
    invoicesSheet:
      config?.kind === 'google_sheets' ? config.invoices_sheet : DEFAULT_INVOICES_SHEET,
    linesSheet: config?.kind === 'google_sheets' ? (config.lines_sheet ?? '') : '',
  }
}

export function isComplete(values: TargetFormValues): boolean {
  if (!values.name.trim()) return false
  if (values.kind === 'webhook') return Boolean(values.url.trim())
  return Boolean(values.spreadsheet.trim() && values.invoicesSheet.trim())
}

export function toExportTargetIn(values: TargetFormValues): ExportTargetIn {
  const base = { name: values.name.trim(), enabled: values.enabled }
  if (values.kind === 'google_sheets') {
    return {
      ...base,
      config: {
        kind: 'google_sheets',
        // The API accepts a full spreadsheet link and stores its id.
        spreadsheet_id: values.spreadsheet.trim(),
        invoices_sheet: values.invoicesSheet.trim(),
        lines_sheet: values.linesSheet.trim() || null,
      },
    }
  }
  // The API keeps the stored secret when `secret` is omitted and removes it on null.
  const config: WebhookConfigIn = { kind: 'webhook', url: values.url.trim() }
  const secret = values.secret.trim()
  if (values.removeSecret) config.secret = null
  else if (secret) config.secret = secret
  return { ...base, config }
}

// Toggling `enabled` resends the stored target; the secret is omitted, so it is kept.
export function withEnabled(target: ExportTargetOut, enabled: boolean): ExportTargetIn {
  const { config } = target
  return {
    name: target.name,
    enabled,
    config:
      config.kind === 'webhook'
        ? { kind: 'webhook', url: config.url }
        : {
            kind: 'google_sheets',
            spreadsheet_id: config.spreadsheet_id,
            invoices_sheet: config.invoices_sheet,
            lines_sheet: config.lines_sheet,
          },
  }
}

export function spreadsheetUrl(spreadsheetId: string): string {
  return `https://docs.google.com/spreadsheets/d/${encodeURIComponent(spreadsheetId)}/edit`
}

export type SaveError =
  | 'invalid'
  | 'privateUrl'
  | 'spreadsheetInUse'
  | 'spreadsheetNotOwned'
  | 'spreadsheetNotShared'
  | 'spreadsheetCheckFailed'
  | 'exists'
  | 'failed'

const errorByDetail: Record<string, SaveError> = {
  webhook_url_not_public: 'privateUrl',
  spreadsheet_in_use: 'spreadsheetInUse',
  spreadsheet_not_owned: 'spreadsheetNotOwned',
  spreadsheet_not_shared: 'spreadsheetNotShared',
  spreadsheet_check_failed: 'spreadsheetCheckFailed',
  target_exists: 'exists',
}

export function saveErrorOf(error: unknown): SaveError {
  if (!(error instanceof ApiError)) return 'failed'
  const body = error.body as { detail?: unknown } | null
  const known = typeof body?.detail === 'string' ? errorByDetail[body.detail] : undefined
  if (known) return known
  return error.status === 422 ? 'invalid' : 'failed'
}

export type DeleteError = 'hasJobs' | 'failed'

export function deleteErrorOf(error: unknown): DeleteError {
  return error instanceof ApiError && error.status === 409 ? 'hasJobs' : 'failed'
}
