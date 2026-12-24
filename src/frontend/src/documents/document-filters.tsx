import { useEffect, useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useListCounterparties } from '@/api/generated/counterparties/counterparties'
import type { DocumentStatus } from '@/api/generated/model'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { docTypes, type DocumentsSearch, hasFilters, sources, statuses } from '@/documents/filters'

const SEARCH_DELAY_MS = 300

const selectClass =
  'h-8 rounded-lg border border-input bg-transparent px-2.5 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30'

interface Props {
  search: DocumentsSearch
  onChange: (next: DocumentsSearch) => void
}

export function DocumentFilters({ search, onChange }: Props) {
  const { t } = useTranslation()
  const id = useId()
  const [query, setQuery] = useState(search.q ?? '')
  const [syncedQ, setSyncedQ] = useState(search.q)
  // Back/forward navigation changes q without typing.
  if (search.q !== syncedQ) {
    setSyncedQ(search.q)
    if ((search.q ?? '') !== query.trim()) setQuery(search.q ?? '')
  }
  const counterparties = useListCounterparties({ limit: 200 })
  const counterpartyList = counterparties.data?.status === 200 ? counterparties.data.data.items : []

  const patch = (changes: Partial<DocumentsSearch>) => {
    onChange({ ...search, ...changes, page: undefined })
  }

  useEffect(() => {
    const term = query.trim()
    if (term === (search.q ?? '')) return
    const timer = setTimeout(() => {
      onChange({ ...search, q: term || undefined, page: undefined })
    }, SEARCH_DELAY_MS)
    return () => {
      clearTimeout(timer)
    }
  }, [query, search, onChange])

  const toggleStatus = (value: DocumentStatus) => {
    const selected = search.status ?? []
    const next = selected.includes(value)
      ? selected.filter((s) => s !== value)
      : statuses.filter((s) => s === value || selected.includes(s))
    patch({ status: next.length > 0 ? next : undefined })
  }

  const field = (name: string) => `${id}-${name}`

  return (
    <div className="flex flex-col gap-3">
      <Input
        type="search"
        className="max-w-md"
        aria-label={t('documents.filters.search')}
        placeholder={t('documents.filters.search')}
        value={query}
        onChange={(event) => {
          setQuery(event.target.value)
        }}
      />
      <div
        role="group"
        aria-label={t('documents.filter.label')}
        className="flex flex-wrap items-center gap-2"
      >
        <Button
          size="sm"
          variant={search.status ? 'outline' : 'secondary'}
          aria-pressed={!search.status}
          onClick={() => {
            patch({ status: undefined })
          }}
        >
          {t('documents.filter.all')}
        </Button>
        {statuses.map((value) => {
          const active = search.status?.includes(value) ?? false
          return (
            <Button
              key={value}
              size="sm"
              variant={active ? 'secondary' : 'outline'}
              aria-pressed={active}
              onClick={() => {
                toggleStatus(value)
              }}
            >
              {t(`documents.status.${value}`)}
            </Button>
          )
        })}
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={field('source')}>{t('documents.filters.source')}</Label>
          <select
            id={field('source')}
            className={selectClass}
            value={search.source ?? ''}
            onChange={(event) => {
              patch({ source: sources.find((s) => s === event.target.value) })
            }}
          >
            <option value="">{t('documents.filters.any')}</option>
            {sources.map((value) => (
              <option key={value} value={value}>
                {t(`documents.source.${value}`)}
              </option>
            ))}
          </select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={field('type')}>{t('documents.filters.type')}</Label>
          <select
            id={field('type')}
            className={selectClass}
            value={search.type ?? ''}
            onChange={(event) => {
              patch({ type: docTypes.find((d) => d === event.target.value) })
            }}
          >
            <option value="">{t('documents.filters.any')}</option>
            {docTypes.map((value) => (
              <option key={value} value={value}>
                {t(`documents.docType.${value}`)}
              </option>
            ))}
          </select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={field('counterparty')}>{t('documents.filters.counterparty')}</Label>
          <select
            id={field('counterparty')}
            className={`${selectClass} max-w-60`}
            value={search.counterparty ?? ''}
            onChange={(event) => {
              patch({ counterparty: event.target.value || undefined })
            }}
          >
            <option value="">{t('documents.filters.any')}</option>
            {search.counterparty && !counterpartyList.some((c) => c.id === search.counterparty) && (
              <option value={search.counterparty}>{t('documents.filters.selected')}</option>
            )}
            {counterpartyList.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={field('from')}>{t('documents.filters.from')}</Label>
          <Input
            id={field('from')}
            type="date"
            className="w-40"
            value={search.from ?? ''}
            max={search.to}
            onChange={(event) => {
              patch({ from: event.target.value || undefined })
            }}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={field('to')}>{t('documents.filters.to')}</Label>
          <Input
            id={field('to')}
            type="date"
            className="w-40"
            value={search.to ?? ''}
            min={search.from}
            onChange={(event) => {
              patch({ to: event.target.value || undefined })
            }}
          />
        </div>
        {hasFilters(search) && (
          <Button
            variant="ghost"
            onClick={() => {
              setQuery('')
              onChange({})
            }}
          >
            {t('documents.filters.reset')}
          </Button>
        )}
      </div>
    </div>
  )
}
