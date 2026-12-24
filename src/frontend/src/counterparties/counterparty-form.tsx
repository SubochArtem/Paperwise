import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { CounterpartyIn, CounterpartyOut } from '@/api/generated/model'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { toCounterpartyIn, type SaveError } from '@/counterparties/form'

interface Props {
  initial?: CounterpartyOut
  submitLabel: string
  busy: boolean
  error: SaveError | null
  saved?: boolean
  onChange?: () => void
  onSubmit: (body: CounterpartyIn) => void
}

export function CounterpartyForm({
  initial,
  submitLabel,
  busy,
  error,
  saved = false,
  onChange,
  onSubmit,
}: Props) {
  const { t } = useTranslation()
  const [name, setName] = useState(initial?.name ?? '')
  const [taxId, setTaxId] = useState(initial?.tax_id ?? '')
  const [aliases, setAliases] = useState(initial?.aliases.join('\n') ?? '')
  const edit = (set: (value: string) => void) => (value: string) => {
    set(value)
    onChange?.()
  }

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault()
        onSubmit(toCounterpartyIn(name, taxId, aliases))
      }}
    >
      <Field id="counterparty-name" label={t('counterparties.fields.name')}>
        <Input
          id="counterparty-name"
          required
          maxLength={300}
          value={name}
          aria-invalid={error === 'invalid' || undefined}
          onChange={(event) => {
            edit(setName)(event.target.value)
          }}
        />
      </Field>
      <Field id="counterparty-tax-id" label={t('counterparties.fields.taxId')}>
        <Input
          id="counterparty-tax-id"
          maxLength={50}
          value={taxId}
          aria-invalid={error === 'taxIdTaken' || undefined}
          onChange={(event) => {
            edit(setTaxId)(event.target.value)
          }}
        />
      </Field>
      <Field
        id="counterparty-aliases"
        label={t('counterparties.fields.aliases')}
        hint={t('counterparties.fields.aliasesHint')}
      >
        <textarea
          id="counterparty-aliases"
          rows={4}
          value={aliases}
          onChange={(event) => {
            edit(setAliases)(event.target.value)
          }}
          className="w-full rounded-lg border border-input bg-card px-2.5 py-1.5 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30"
        />
      </Field>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {t(`counterparties.errors.${error}`)}
        </p>
      )}
      <div className="flex items-center gap-3">
        <Button type="submit" disabled={busy || name.trim() === ''}>
          {submitLabel}
        </Button>
        {saved && (
          <span role="status" className="text-sm text-muted-foreground">
            {t('counterparties.actions.saved')}
          </span>
        )}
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
