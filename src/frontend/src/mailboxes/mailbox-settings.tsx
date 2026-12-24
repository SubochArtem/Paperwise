import { useQueryClient } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import {
  getListMailboxesQueryKey,
  useCreateMailbox,
  useDeleteMailbox,
  useListMailboxes,
  useUpdateMailbox,
} from '@/api/generated/mailboxes/mailboxes'
import type { MailboxIn, MailboxOut } from '@/api/generated/model'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useCurrentUser } from '@/auth/session'
import { formatDateTime } from '@/documents/format'
import {
  initialValues,
  isComplete,
  saveErrorOf,
  toMailboxIn,
  type MailboxFormValues,
  type SaveError,
} from '@/mailboxes/form'

export function MailboxSettings() {
  const { t } = useTranslation()
  const { data, isPending, isError } = useListMailboxes()
  const mailboxes = data?.status === 200 ? data.data : undefined
  const [creating, setCreating] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  // A demo user connects one personal mailbox.
  const isDemo = useCurrentUser()?.role === 'demo'
  const canAdd = !isDemo || mailboxes?.length === 0

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="text-lg font-semibold">{t('mailboxes.title')}</h2>
          <p className="text-sm text-muted-foreground">
            {isDemo ? t('mailboxes.demoDescription') : t('mailboxes.description')}
          </p>
        </div>
        {!creating && canAdd && (
          <Button
            onClick={() => {
              setCreating(true)
            }}
          >
            <Plus aria-hidden />
            {t('mailboxes.add')}
          </Button>
        )}
      </div>
      {creating && (
        <CreateMailbox
          onDone={() => {
            setCreating(false)
          }}
        />
      )}
      {isPending ? (
        <p className="text-sm text-muted-foreground">{t('mailboxes.loading')}</p>
      ) : isError || !mailboxes ? (
        <p className="text-sm text-destructive">{t('mailboxes.loadError')}</p>
      ) : mailboxes.length === 0 ? (
        !creating && <p className="text-sm text-muted-foreground">{t('mailboxes.empty')}</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {mailboxes.map((mailbox) =>
            editingId === mailbox.id ? (
              <li key={mailbox.id}>
                <EditMailbox
                  mailbox={mailbox}
                  onDone={() => {
                    setEditingId(null)
                  }}
                />
              </li>
            ) : (
              <MailboxRow
                key={mailbox.id}
                mailbox={mailbox}
                onEdit={() => {
                  setEditingId(mailbox.id)
                }}
              />
            ),
          )}
        </ul>
      )}
    </div>
  )
}

function useInvalidateMailboxes() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: getListMailboxesQueryKey() })
}

function CreateMailbox({ onDone }: { onDone: () => void }) {
  const { t } = useTranslation()
  const invalidate = useInvalidateMailboxes()
  const create = useCreateMailbox({
    mutation: {
      onSuccess: async () => {
        await invalidate()
        onDone()
      },
    },
  })
  return (
    <MailboxForm
      submitLabel={create.isPending ? t('mailboxes.creating') : t('mailboxes.create')}
      busy={create.isPending}
      error={create.isError ? saveErrorOf(create.error) : null}
      onChange={create.reset}
      onCancel={onDone}
      onSubmit={(data) => {
        create.mutate({ data })
      }}
    />
  )
}

function EditMailbox({ mailbox, onDone }: { mailbox: MailboxOut; onDone: () => void }) {
  const { t } = useTranslation()
  const invalidate = useInvalidateMailboxes()
  const update = useUpdateMailbox({
    mutation: {
      onSuccess: async () => {
        await invalidate()
        onDone()
      },
    },
  })
  return (
    <MailboxForm
      initial={mailbox}
      submitLabel={update.isPending ? t('mailboxes.saving') : t('mailboxes.save')}
      busy={update.isPending}
      error={update.isError ? saveErrorOf(update.error) : null}
      onChange={update.reset}
      onCancel={onDone}
      onSubmit={(data) => {
        update.mutate({ mailboxId: mailbox.id, data })
      }}
    />
  )
}

function MailboxRow({ mailbox, onEdit }: { mailbox: MailboxOut; onEdit: () => void }) {
  const { t, i18n } = useTranslation()
  const invalidate = useInvalidateMailboxes()
  const toggle = useUpdateMailbox({ mutation: { onSettled: invalidate } })
  const remove = useDeleteMailbox({ mutation: { onSuccess: invalidate } })
  const busy = toggle.isPending || remove.isPending

  return (
    <li className="flex flex-col gap-2 rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{mailbox.name}</span>
            <Badge variant={mailbox.enabled ? 'success' : 'outline'}>
              {mailbox.enabled ? t('mailboxes.enabled') : t('mailboxes.disabled')}
            </Badge>
          </div>
          <span className="truncate text-sm text-muted-foreground">
            {mailbox.username} · {mailbox.host}:{mailbox.port} · {mailbox.folder}
          </span>
          <span className="text-xs text-muted-foreground">
            {mailbox.last_polled_at
              ? t('mailboxes.lastPolled', {
                  time: formatDateTime(mailbox.last_polled_at, i18n.language),
                })
              : t('mailboxes.notPolled')}
          </span>
          {mailbox.last_error && (
            <p role="alert" className="text-sm text-destructive">
              {t('mailboxes.lastError', { error: mailbox.last_error })}
            </p>
          )}
        </div>
        <div className="flex gap-2">
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={() => {
              toggle.mutate({
                mailboxId: mailbox.id,
                data: toMailboxIn({ ...initialValues(mailbox), enabled: !mailbox.enabled }),
              })
            }}
          >
            {mailbox.enabled ? t('mailboxes.disable') : t('mailboxes.enable')}
          </Button>
          <Button size="sm" variant="outline" disabled={busy} onClick={onEdit}>
            {t('mailboxes.edit')}
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={() => {
              if (window.confirm(t('mailboxes.confirmDelete', { name: mailbox.name }))) {
                remove.mutate({ mailboxId: mailbox.id })
              }
            }}
          >
            {remove.isPending ? t('mailboxes.deleting') : t('mailboxes.delete')}
          </Button>
        </div>
      </div>
      {(toggle.isError || remove.isError) && (
        <p role="alert" className="text-sm text-destructive">
          {t('mailboxes.errors.failed')}
        </p>
      )}
    </li>
  )
}

interface FormProps {
  initial?: MailboxOut
  submitLabel: string
  busy: boolean
  error: SaveError | null
  onChange: () => void
  onSubmit: (body: MailboxIn) => void
  onCancel: () => void
}

function MailboxForm({
  initial,
  submitLabel,
  busy,
  error,
  onChange,
  onSubmit,
  onCancel,
}: FormProps) {
  const { t } = useTranslation()
  const [values, setValues] = useState(() => initialValues(initial))
  const idPrefix = `mailbox-${initial?.id ?? 'new'}`
  const set = <K extends keyof MailboxFormValues>(key: K, value: MailboxFormValues[K]) => {
    setValues((prev) => ({ ...prev, [key]: value }))
    onChange()
  }

  return (
    <form
      className="flex flex-col gap-4 rounded-xl border bg-card p-4"
      aria-label={initial ? t('mailboxes.editTitle') : t('mailboxes.newTitle')}
      onSubmit={(event) => {
        event.preventDefault()
        onSubmit(toMailboxIn(values))
      }}
    >
      <Field id={`${idPrefix}-name`} label={t('mailboxes.fields.name')}>
        <Input
          id={`${idPrefix}-name`}
          required
          maxLength={200}
          value={values.name}
          onChange={(event) => {
            set('name', event.target.value)
          }}
        />
      </Field>
      <div className="grid gap-4 sm:grid-cols-[1fr_8rem]">
        <Field id={`${idPrefix}-host`} label={t('mailboxes.fields.host')}>
          <Input
            id={`${idPrefix}-host`}
            required
            maxLength={255}
            placeholder="imap.example.com"
            value={values.host}
            onChange={(event) => {
              set('host', event.target.value)
            }}
          />
        </Field>
        <Field id={`${idPrefix}-port`} label={t('mailboxes.fields.port')}>
          <Input
            id={`${idPrefix}-port`}
            type="number"
            required
            min={1}
            max={65535}
            value={values.port}
            onChange={(event) => {
              set('port', event.target.value)
            }}
          />
        </Field>
      </div>
      <label htmlFor={`${idPrefix}-ssl`} className="flex items-center gap-2 text-sm">
        <input
          id={`${idPrefix}-ssl`}
          type="checkbox"
          className="size-4 accent-primary"
          checked={values.useSsl}
          onChange={(event) => {
            set('useSsl', event.target.checked)
          }}
        />
        {t('mailboxes.fields.useSsl')}
      </label>
      <Field id={`${idPrefix}-username`} label={t('mailboxes.fields.username')}>
        <Input
          id={`${idPrefix}-username`}
          required
          maxLength={255}
          autoComplete="off"
          value={values.username}
          onChange={(event) => {
            set('username', event.target.value)
          }}
        />
      </Field>
      <Field
        id={`${idPrefix}-password`}
        label={t('mailboxes.fields.password')}
        hint={initial ? t('mailboxes.fields.passwordKeepHint') : t('mailboxes.fields.passwordHint')}
      >
        <Input
          id={`${idPrefix}-password`}
          type="password"
          required={!initial}
          autoComplete="new-password"
          maxLength={500}
          value={values.password}
          onChange={(event) => {
            set('password', event.target.value)
          }}
        />
      </Field>
      <Field
        id={`${idPrefix}-folder`}
        label={t('mailboxes.fields.folder')}
        hint={t('mailboxes.fields.folderHint')}
      >
        <Input
          id={`${idPrefix}-folder`}
          required
          maxLength={255}
          value={values.folder}
          onChange={(event) => {
            set('folder', event.target.value)
          }}
        />
      </Field>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {t(`mailboxes.errors.${error}`)}
        </p>
      )}
      <div className="flex gap-2">
        <Button type="submit" disabled={busy || !isComplete(values, Boolean(initial))}>
          {submitLabel}
        </Button>
        <Button type="button" variant="outline" disabled={busy} onClick={onCancel}>
          {t('mailboxes.cancel')}
        </Button>
      </div>
    </form>
  )
}

function Field({
  id,
  label,
  hint,
  children,
}: {
  id: string
  label: string
  hint?: string
  children: React.ReactNode
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      {children}
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  )
}
