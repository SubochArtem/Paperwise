import { ApiError } from '@/api/client'
import type { MailboxIn, MailboxOut } from '@/api/generated/model'

export interface MailboxFormValues {
  name: string
  host: string
  port: string
  useSsl: boolean
  username: string
  password: string
  folder: string
  enabled: boolean
}

export function initialValues(mailbox?: MailboxOut): MailboxFormValues {
  return {
    name: mailbox?.name ?? '',
    host: mailbox?.host ?? '',
    port: String(mailbox?.port ?? 993),
    useSsl: mailbox?.use_ssl ?? true,
    username: mailbox?.username ?? '',
    password: '',
    folder: mailbox?.folder ?? 'INBOX',
    enabled: mailbox?.enabled ?? true,
  }
}

export function isComplete(values: MailboxFormValues, editing: boolean): boolean {
  return Boolean(
    values.name.trim() &&
    values.host.trim() &&
    values.username.trim() &&
    values.folder.trim() &&
    Number.isInteger(Number(values.port)) &&
    (editing || values.password),
  )
}

export function toMailboxIn(values: MailboxFormValues): MailboxIn {
  const body: MailboxIn = {
    name: values.name.trim(),
    host: values.host.trim(),
    port: Number(values.port),
    use_ssl: values.useSsl,
    username: values.username.trim(),
    folder: values.folder.trim(),
    enabled: values.enabled,
  }
  // Omitted password keeps the stored one.
  return values.password ? { ...body, password: values.password } : body
}

export type SaveError = 'invalid' | 'hostNotPublic' | 'portNotAllowed' | 'exists' | 'failed'

const errorByDetail: Record<string, SaveError> = {
  mailbox_host_not_public: 'hostNotPublic',
  mailbox_port_not_allowed: 'portNotAllowed',
  mailbox_exists: 'exists',
}

export function saveErrorOf(error: unknown): SaveError {
  if (!(error instanceof ApiError)) return 'failed'
  const body = error.body as { detail?: unknown } | null
  const known = typeof body?.detail === 'string' ? errorByDetail[body.detail] : undefined
  if (known) return known
  return error.status === 422 ? 'invalid' : 'failed'
}
