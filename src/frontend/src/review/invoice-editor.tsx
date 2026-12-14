import { Plus, Trash2 } from 'lucide-react'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import type { IssueOut } from '@/api/generated/model'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  emptyLine,
  fieldId,
  fieldValue,
  headerFields,
  isChanged,
  lineFields,
  partyFields,
  pathMatches,
  totalFields,
  type InvoiceForm,
  type LineField,
  type LineForm,
  type PartyForm,
} from '@/review/invoice-form'
import { cn } from 'cn'

interface Props {
  form: InvoiceForm
  original: InvoiceForm
  issues: IssueOut[]
  serverErrors: string[]
  onChange?: (form: InvoiceForm) => void
}

const dateFields = new Set<string>(['issue_date', 'due_date', 'contract_date'])
const wideLineFields = new Set<LineField>(['description'])

export function InvoiceEditor({ form, original, issues, serverErrors, onChange }: Props) {
  const { t } = useTranslation()
  const readOnly = !onChange

  const field = (path: string, label: string, set: (value: string) => void, type = 'text') => {
    const changed = isChanged(original, form, path)
    // An edited field is considered handled; server-side errors always show.
    const matching = changed ? [] : issues.filter((i) => pathMatches(i.field_path, path))
    const error =
      serverErrors.some((p) => pathMatches(p, path)) || matching.some((i) => i.severity === 'error')
    const warning = !error && matching.length > 0
    return (
      <FieldInput
        key={path}
        path={path}
        label={label}
        value={fieldValue(form, path) ?? ''}
        type={type}
        readOnly={readOnly}
        error={error}
        warning={warning}
        changed={changed}
        onChange={set}
      />
    )
  }

  const update = (patch: Partial<InvoiceForm>) => onChange?.({ ...form, ...patch })
  const updateParty = (role: 'supplier' | 'buyer', patch: Partial<PartyForm>) => {
    update({ [role]: { ...form[role], ...patch } })
  }
  const updateLine = (index: number, patch: Partial<LineForm>) => {
    update({ lines: form.lines.map((line, i) => (i === index ? { ...line, ...patch } : line)) })
  }

  return (
    <div className="flex flex-col gap-6">
      <Section title={t('review.sections.invoice')}>
        <div className="grid grid-cols-2 gap-3">
          {headerFields.map((f) =>
            field(
              f,
              t(`review.fields.${f}`),
              (value) => {
                update({ [f]: value })
              },
              dateFields.has(f) ? 'date' : 'text',
            ),
          )}
        </div>
      </Section>

      {(['supplier', 'buyer'] as const).map((role) => (
        <Section key={role} title={t(`review.sections.${role}`)}>
          <div className="grid grid-cols-2 gap-3">
            {partyFields.map((f) =>
              field(`${role}.${f}`, t(`review.fields.party.${f}`), (value) => {
                updateParty(role, { [f]: value })
              }),
            )}
          </div>
        </Section>
      ))}

      <Section title={t('review.sections.lines')}>
        {form.lines.length === 0 && (
          <p className="text-sm text-muted-foreground">{t('review.lines.empty')}</p>
        )}
        {form.lines.map((line, index) => (
          <div key={line.key} className="flex flex-col gap-2 rounded-lg border p-3">
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium">
                {t('review.fields.lineN', { n: index + 1 })}
              </span>
              {!readOnly && (
                <Button
                  type="button"
                  size="icon-xs"
                  variant="ghost"
                  aria-label={t('review.lines.remove', { n: index + 1 })}
                  onClick={() => {
                    update({ lines: form.lines.filter((_, i) => i !== index) })
                  }}
                >
                  <Trash2 />
                </Button>
              )}
            </div>
            <div className="grid grid-cols-4 gap-2">
              {lineFields.map((f) => (
                <div key={f} className={wideLineFields.has(f) ? 'col-span-4' : undefined}>
                  {field(`lines[${String(index)}].${f}`, t(`review.fields.line.${f}`), (value) => {
                    updateLine(index, { [f]: value })
                  })}
                </div>
              ))}
            </div>
          </div>
        ))}
        {!readOnly && (
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="self-start"
            onClick={() => {
              update({ lines: [...form.lines, emptyLine()] })
            }}
          >
            <Plus />
            {t('review.lines.add')}
          </Button>
        )}
      </Section>

      <Section title={t('review.sections.totals')}>
        <div className="grid grid-cols-3 gap-3">
          {totalFields.map((f) =>
            field(f, t(`review.fields.${f}`), (value) => {
              update({ [f]: value })
            }),
          )}
        </div>
      </Section>
    </div>
  )
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-sm font-semibold tracking-wide text-muted-foreground uppercase">
        {title}
      </h2>
      {children}
    </section>
  )
}

interface FieldInputProps {
  path: string
  label: string
  value: string
  type: string
  readOnly: boolean
  error: boolean
  warning: boolean
  changed: boolean
  onChange: (value: string) => void
}

function FieldInput({
  path,
  label,
  value,
  type,
  readOnly,
  error,
  warning,
  changed,
  onChange,
}: FieldInputProps) {
  const { t } = useTranslation()
  const id = fieldId(path)
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="flex items-center gap-1.5 text-xs text-muted-foreground">
        {label}
        {changed && (
          <span
            className="size-1.5 rounded-full bg-blue-500"
            title={t('review.changed')}
            aria-label={t('review.changed')}
          />
        )}
      </label>
      <Input
        id={id}
        type={type}
        value={value}
        readOnly={readOnly}
        aria-invalid={error || undefined}
        className={cn(
          warning && 'border-amber-500 dark:border-amber-400',
          readOnly && 'bg-muted/40 focus-visible:ring-0',
        )}
        onChange={(event) => {
          onChange(event.target.value)
        }}
      />
    </div>
  )
}
