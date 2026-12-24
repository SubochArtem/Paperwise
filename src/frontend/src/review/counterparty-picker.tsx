import { keepPreviousData } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useDeferredValue, useState } from 'react'
import { useTranslation } from 'react-i18next'
import {
  useGetCounterparty,
  useListCounterparties,
} from '@/api/generated/counterparties/counterparties'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

const SEARCH_LIMIT = 10

interface Props {
  value: string | null
  onChange?: (id: string | null) => void
}

export function CounterpartyPicker({ value, onChange }: Props) {
  const { t } = useTranslation()
  const [searching, setSearching] = useState(false)
  const current = useGetCounterparty(value ?? '', { query: { enabled: value !== null } })
  const counterparty = current.data?.status === 200 ? current.data.data : undefined

  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2 rounded-lg border bg-card px-3 py-2 text-sm">
        {value === null ? (
          <span className="text-muted-foreground">{t('review.counterparty.none')}</span>
        ) : counterparty ? (
          <span>
            <Link
              to="/counterparties/$counterpartyId"
              params={{ counterpartyId: counterparty.id }}
              target="_blank"
              className="font-medium hover:underline"
            >
              {counterparty.name}
            </Link>
            {counterparty.tax_id && (
              <span className="text-muted-foreground"> · {counterparty.tax_id}</span>
            )}
          </span>
        ) : (
          <span className="text-muted-foreground">{t('review.counterparty.loading')}</span>
        )}
        {onChange && !searching && (
          <span className="flex shrink-0 gap-1">
            <Button
              type="button"
              size="xs"
              variant="outline"
              onClick={() => {
                setSearching(true)
              }}
            >
              {t('review.counterparty.change')}
            </Button>
            {value !== null && (
              <Button
                type="button"
                size="xs"
                variant="ghost"
                onClick={() => {
                  onChange(null)
                }}
              >
                {t('review.counterparty.unlink')}
              </Button>
            )}
          </span>
        )}
      </div>
      {onChange && searching && (
        <CounterpartySearch
          onSelect={(id) => {
            onChange(id)
            setSearching(false)
          }}
          onCancel={() => {
            setSearching(false)
          }}
        />
      )}
    </div>
  )
}

function CounterpartySearch({
  onSelect,
  onCancel,
}: {
  onSelect: (id: string) => void
  onCancel: () => void
}) {
  const { t } = useTranslation()
  const [query, setQuery] = useState('')
  const q = useDeferredValue(query.trim())
  const { data, isPending } = useListCounterparties(
    { q: q || undefined, limit: SEARCH_LIMIT },
    { query: { placeholderData: keepPreviousData } },
  )
  const items = data?.status === 200 ? data.data.items : []

  return (
    <div className="flex flex-col gap-2 rounded-lg border bg-card p-2">
      <div className="flex gap-2">
        <Input
          autoFocus
          type="search"
          aria-label={t('review.counterparty.search')}
          placeholder={t('review.counterparty.search')}
          value={query}
          onChange={(event) => {
            setQuery(event.target.value)
          }}
        />
        <Button type="button" size="default" variant="ghost" onClick={onCancel}>
          {t('review.counterparty.cancel')}
        </Button>
      </div>
      {isPending ? (
        <p className="px-2 text-sm text-muted-foreground">{t('review.counterparty.loading')}</p>
      ) : items.length === 0 ? (
        <p className="px-2 text-sm text-muted-foreground">{t('review.counterparty.noResults')}</p>
      ) : (
        <ul className="flex max-h-60 flex-col overflow-auto">
          {items.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                className="w-full rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted"
                onClick={() => {
                  onSelect(item.id)
                }}
              >
                <span className="font-medium">{item.name}</span>
                {item.tax_id && <span className="text-muted-foreground"> · {item.tax_id}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
