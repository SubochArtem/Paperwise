import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useGetGoogleSheetsAccount } from '@/api/generated/export/export'
import type { ExportTargetIn, ExportTargetOut } from '@/api/generated/model'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  DEFAULT_INVOICES_SHEET,
  initialValues,
  isComplete,
  targetKinds,
  toExportTargetIn,
  type SaveError,
  type TargetFormValues,
  type TargetKind,
} from '@/export/form'

interface Props {
  initial?: ExportTargetOut
  kinds?: TargetKind[]
  submitLabel: string
  busy: boolean
  error: SaveError | null
  onChange: () => void
  onSubmit: (body: ExportTargetIn) => void
  onCancel: () => void
}

export function TargetForm({
  initial,
  kinds = targetKinds,
  submitLabel,
  busy,
  error,
  onChange,
  onSubmit,
  onCancel,
}: Props) {
  const { t } = useTranslation()
  const [values, setValues] = useState(() => initialValues(initial, kinds[0]))
  const idPrefix = `target-${initial?.id ?? 'new'}`
  const hasSecret = initial?.config.kind === 'webhook' && initial.config.has_secret
  const set = <K extends keyof TargetFormValues>(key: K, value: TargetFormValues[K]) => {
    setValues((prev) => ({ ...prev, [key]: value }))
    onChange()
  }

  return (
    <form
      className="flex flex-col gap-4 rounded-xl border bg-card p-4"
      aria-label={initial ? t('export.targets.editTitle') : t('export.targets.newTitle')}
      onSubmit={(event) => {
        event.preventDefault()
        onSubmit(toExportTargetIn(values))
      }}
    >
      <Field id={`${idPrefix}-name`} label={t('export.targets.fields.name')}>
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
      {!initial && kinds.length > 1 && (
        <fieldset className="flex flex-col gap-1.5">
          <legend className="mb-1.5 text-sm font-medium">{t('export.targets.fields.kind')}</legend>
          <div className="flex flex-wrap gap-4">
            {kinds.map((kind) => (
              <label key={kind} className="flex items-center gap-2 text-sm">
                <input
                  type="radio"
                  name={`${idPrefix}-kind`}
                  className="size-4 accent-primary"
                  checked={values.kind === kind}
                  onChange={() => {
                    set('kind', kind)
                  }}
                />
                {t(`export.targets.kinds.${kind}`)}
              </label>
            ))}
          </div>
        </fieldset>
      )}
      {values.kind === 'webhook' ? (
        <>
          <Field
            id={`${idPrefix}-url`}
            label={t('export.targets.fields.url')}
            hint={t('export.targets.fields.urlHint')}
          >
            <Input
              id={`${idPrefix}-url`}
              type="url"
              required
              maxLength={2000}
              placeholder="https://"
              value={values.url}
              aria-invalid={error === 'invalid' || error === 'privateUrl' || undefined}
              onChange={(event) => {
                set('url', event.target.value)
              }}
            />
          </Field>
          <Field
            id={`${idPrefix}-secret`}
            label={t('export.targets.fields.secret')}
            hint={
              hasSecret
                ? t('export.targets.fields.secretKeepHint')
                : t('export.targets.fields.secretHint')
            }
          >
            <Input
              id={`${idPrefix}-secret`}
              type="password"
              autoComplete="off"
              maxLength={200}
              value={values.secret}
              disabled={values.removeSecret}
              onChange={(event) => {
                set('secret', event.target.value)
              }}
            />
          </Field>
          {hasSecret && (
            <Checkbox
              id={`${idPrefix}-remove-secret`}
              label={t('export.targets.fields.removeSecret')}
              checked={values.removeSecret}
              onChange={(checked) => {
                set('removeSecret', checked)
              }}
            />
          )}
        </>
      ) : (
        <SheetsFields
          idPrefix={idPrefix}
          values={values}
          invalid={error === 'invalid'}
          onChange={set}
        />
      )}
      <Checkbox
        id={`${idPrefix}-enabled`}
        label={t('export.targets.fields.enabled')}
        checked={values.enabled}
        onChange={(checked) => {
          set('enabled', checked)
        }}
      />
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {t(
            error === 'invalid' && values.kind === 'google_sheets'
              ? 'export.targets.errors.invalidSheets'
              : `export.targets.errors.${error}`,
          )}
        </p>
      )}
      <div className="flex items-center gap-2">
        <Button type="submit" disabled={busy || !isComplete(values)}>
          {submitLabel}
        </Button>
        <Button type="button" variant="ghost" onClick={onCancel}>
          {t('export.targets.actions.cancel')}
        </Button>
      </div>
    </form>
  )
}

function SheetsFields({
  idPrefix,
  values,
  invalid,
  onChange,
}: {
  idPrefix: string
  values: TargetFormValues
  invalid: boolean
  onChange: <K extends keyof TargetFormValues>(key: K, value: TargetFormValues[K]) => void
}) {
  const { t } = useTranslation()
  const account = useGetGoogleSheetsAccount()
  const email = account.data?.status === 200 ? account.data.data.email : undefined

  return (
    <>
      {email === null ? (
        <p role="alert" className="text-sm text-destructive">
          {t('export.targets.sheets.notConfigured')}
        </p>
      ) : (
        email && (
          <p className="rounded-md bg-muted p-3 text-sm">
            {t('export.targets.sheets.shareWith')}{' '}
            <code className="font-mono break-all select-all">{email}</code>
          </p>
        )
      )}
      <Field
        id={`${idPrefix}-spreadsheet`}
        label={t('export.targets.fields.spreadsheet')}
        hint={t('export.targets.fields.spreadsheetHint')}
      >
        <Input
          id={`${idPrefix}-spreadsheet`}
          required
          maxLength={2000}
          placeholder="https://docs.google.com/spreadsheets/d/…"
          value={values.spreadsheet}
          aria-invalid={invalid || undefined}
          onChange={(event) => {
            onChange('spreadsheet', event.target.value)
          }}
        />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field
          id={`${idPrefix}-invoices-sheet`}
          label={t('export.targets.fields.invoicesSheet')}
          hint={t('export.targets.fields.invoicesSheetHint')}
        >
          <Input
            id={`${idPrefix}-invoices-sheet`}
            required
            maxLength={100}
            placeholder={DEFAULT_INVOICES_SHEET}
            value={values.invoicesSheet}
            onChange={(event) => {
              onChange('invoicesSheet', event.target.value)
            }}
          />
        </Field>
        <Field
          id={`${idPrefix}-lines-sheet`}
          label={t('export.targets.fields.linesSheet')}
          hint={t('export.targets.fields.linesSheetHint')}
        >
          <Input
            id={`${idPrefix}-lines-sheet`}
            maxLength={100}
            placeholder="Lines"
            value={values.linesSheet}
            onChange={(event) => {
              onChange('linesSheet', event.target.value)
            }}
          />
        </Field>
      </div>
    </>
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

function Checkbox({
  id,
  label,
  checked,
  onChange,
}: {
  id: string
  label: string
  checked: boolean
  onChange: (checked: boolean) => void
}) {
  return (
    <label htmlFor={id} className="flex items-center gap-2 text-sm">
      <input
        id={id}
        type="checkbox"
        className="size-4 accent-primary"
        checked={checked}
        onChange={(event) => {
          onChange(event.target.checked)
        }}
      />
      {label}
    </label>
  )
}
