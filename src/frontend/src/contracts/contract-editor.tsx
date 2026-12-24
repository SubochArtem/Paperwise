import { useTranslation } from 'react-i18next'
import type { ContractIssueOut, PenaltyOutput } from '@/api/generated/model'
import { Input } from '@/components/ui/input'
import {
  contractChoices,
  contractFieldId,
  contractFieldValue,
  contractPartyFields,
  dateFields,
  isContractFieldChanged,
  type ContractChoiceField,
  type ContractForm,
  type ContractPartyForm,
  type ContractSide,
  type ContractTextField,
} from '@/contracts/contract-form'
import { Section } from '@/review/invoice-editor'
import { cn } from 'cn'

interface Props {
  form: ContractForm
  original: ContractForm
  issues: ContractIssueOut[]
  serverErrors: string[]
  onChange?: (form: ContractForm) => void
}

type FieldSpec = ContractTextField | ContractChoiceField | { wide: ContractTextField }

const groups: {
  section: 'contract' | 'price' | 'term' | 'payment' | 'termination'
  fields: FieldSpec[]
}[] = [
  { section: 'contract', fields: ['number', 'signed_date', 'kind', { wide: 'subject' }] },
  {
    section: 'price',
    fields: ['total_amount', 'currency', 'amount_includes_vat', 'vat_rate'],
  },
  { section: 'term', fields: ['start_date', 'end_date', 'auto_renewal'] },
  {
    section: 'payment',
    fields: ['prepayment_percent', 'payment_due_days', { wide: 'payment_terms' }],
  },
  {
    section: 'termination',
    fields: ['unilateral_termination', 'termination_notice_days', { wide: 'jurisdiction' }],
  },
]

const selectClass =
  'h-8 w-full rounded-lg border border-input bg-card px-2.5 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-100 aria-invalid:border-destructive dark:bg-input/30'

export function ContractEditor({ form, original, issues, serverErrors, onChange }: Props) {
  const { t } = useTranslation()
  const readOnly = !onChange

  const state = (path: string) => {
    const changed = isContractFieldChanged(original, form, path)
    const matching = changed ? [] : issues.filter((i) => i.field_path === path)
    const error = serverErrors.includes(path) || matching.some((i) => i.severity === 'error')
    return { changed, error, warning: !error && matching.length > 0 }
  }

  const update = (patch: Partial<ContractForm>) => onChange?.({ ...form, ...patch })
  const updateParty = (side: ContractSide, patch: Partial<ContractPartyForm>) => {
    update({ [side]: { ...form[side], ...patch } })
  }

  const renderField = (spec: FieldSpec) => {
    const name = typeof spec === 'string' ? spec : spec.wide
    const wide = typeof spec !== 'string'
    const label = t(`contracts.fields.${name}`)
    const value = contractFieldValue(form, name) ?? ''
    const onValue = (next: string) => {
      update({ [name]: next })
    }
    const control =
      name in contractChoices ? (
        <ChoiceInput
          path={name}
          label={label}
          value={value}
          options={contractChoices[name as ContractChoiceField]}
          optionLabel={(option) => t(`contracts.choices.${name}.${option}` as never)}
          readOnly={readOnly}
          onChange={onValue}
          {...state(name)}
        />
      ) : (
        <TextInput
          path={name}
          label={label}
          value={value}
          type={dateFields.has(name) ? 'date' : 'text'}
          readOnly={readOnly}
          onChange={onValue}
          {...state(name)}
        />
      )
    return (
      <div key={name} className={wide ? 'col-span-2' : undefined}>
        {control}
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-6">
      {groups.slice(0, 1).map(({ section, fields }) => (
        <Section key={section} title={t(`contracts.sections.${section}`)}>
          <div className="grid grid-cols-2 gap-3">{fields.map(renderField)}</div>
        </Section>
      ))}

      {(['supplier', 'customer'] as const).map((side) => (
        <Section key={side} title={t(`contracts.sections.${side}`)}>
          <div className="grid grid-cols-2 gap-3">
            {contractPartyFields.map((f) => {
              const path = `${side}.${f}`
              return (
                <TextInput
                  key={path}
                  path={path}
                  label={t(`contracts.fields.party.${f}`)}
                  value={form[side][f]}
                  type="text"
                  readOnly={readOnly}
                  onChange={(value) => {
                    updateParty(side, { [f]: value })
                  }}
                  {...state(path)}
                />
              )
            })}
          </div>
        </Section>
      ))}

      {groups.slice(1).map(({ section, fields }) => (
        <Section key={section} title={t(`contracts.sections.${section}`)}>
          <div className="grid grid-cols-2 gap-3">{fields.map(renderField)}</div>
        </Section>
      ))}

      <Section title={t('contracts.sections.penalties')}>
        {form.penalties.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t('contracts.penalties.none')}</p>
        ) : (
          <ul className="flex flex-col gap-2 text-sm">
            {form.penalties.map((penalty, index) => (
              <li key={index} className="rounded-lg border bg-card p-3">
                <PenaltyText penalty={penalty} />
              </li>
            ))}
          </ul>
        )}
      </Section>
    </div>
  )
}

function PenaltyText({ penalty }: { penalty: PenaltyOutput }) {
  const { t } = useTranslation()
  const parts = [
    penalty.payer ? t(`contracts.penalties.payer.${penalty.payer}`) : null,
    penalty.rate_percent
      ? t(
          penalty.period === 'day'
            ? 'contracts.penalties.ratePerDay'
            : 'contracts.penalties.rateOnce',
          { rate: penalty.rate_percent },
        )
      : null,
    penalty.cap_percent ? t('contracts.penalties.cap', { cap: penalty.cap_percent }) : null,
  ].filter(Boolean)
  return (
    <>
      {parts.length > 0 && <p className="font-medium">{parts.join(' · ')}</p>}
      {penalty.text && <p className="text-muted-foreground">{penalty.text}</p>}
    </>
  )
}

interface InputProps {
  path: string
  label: string
  value: string
  readOnly: boolean
  error: boolean
  warning: boolean
  changed: boolean
  onChange: (value: string) => void
}

function Label({ path, label, changed }: { path: string; label: string; changed: boolean }) {
  const { t } = useTranslation()
  return (
    <label
      htmlFor={contractFieldId(path)}
      className="flex items-center gap-1.5 text-xs text-muted-foreground"
    >
      {label}
      {changed && (
        <span
          className="size-1.5 rounded-full bg-chart-2"
          title={t('review.changed')}
          aria-label={t('review.changed')}
        />
      )}
    </label>
  )
}

function TextInput({
  path,
  label,
  value,
  type,
  readOnly,
  error,
  warning,
  changed,
  onChange,
}: InputProps & { type: string }) {
  return (
    <div className="flex flex-col gap-1">
      <Label path={path} label={label} changed={changed} />
      <Input
        id={contractFieldId(path)}
        type={type}
        value={value}
        readOnly={readOnly}
        aria-invalid={error || undefined}
        className={cn(warning && 'border-chart-4', readOnly && 'bg-muted/40 focus-visible:ring-0')}
        onChange={(event) => {
          onChange(event.target.value)
        }}
      />
    </div>
  )
}

function ChoiceInput({
  path,
  label,
  value,
  options,
  optionLabel,
  readOnly,
  error,
  warning,
  changed,
  onChange,
}: InputProps & { options: readonly string[]; optionLabel: (option: string) => string }) {
  const { t } = useTranslation()
  return (
    <div className="flex flex-col gap-1">
      <Label path={path} label={label} changed={changed} />
      <select
        id={contractFieldId(path)}
        value={value}
        disabled={readOnly}
        aria-invalid={error || undefined}
        className={cn(selectClass, warning && 'border-chart-4', readOnly && 'bg-muted/40')}
        onChange={(event) => {
          onChange(event.target.value)
        }}
      >
        <option value="">{t('contracts.choices.unknown')}</option>
        {options.map((option) => (
          <option key={option} value={option}>
            {optionLabel(option)}
          </option>
        ))}
      </select>
    </div>
  )
}
