import { keepPreviousData } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { Plus } from 'lucide-react'
import { useDeferredValue, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useListCounterparties } from '@/api/generated/counterparties/counterparties'
import { buttonVariants } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Pagination } from '@/components/pagination'
import { formatDateTime } from '@/documents/format'

const PAGE_SIZE = 25

interface CounterpartiesSearch {
  q?: string
  page?: number
}

function validateSearch(search: Record<string, unknown>): CounterpartiesSearch {
  const q = typeof search.q === 'string' && search.q.trim() ? search.q : undefined
  const page = Number(search.page)
  return { q, page: Number.isInteger(page) && page > 1 ? page : undefined }
}

export const Route = createFileRoute('/counterparties/')({
  validateSearch,
  component: CounterpartiesPage,
})

function CounterpartiesPage() {
  const { t, i18n } = useTranslation()
  const { q, page = 1 } = Route.useSearch()
  const navigate = Route.useNavigate()
  const [query, setQuery] = useState(q ?? '')
  const deferred = useDeferredValue(query.trim())
  const offset = (page - 1) * PAGE_SIZE
  const { data, isPending, isError } = useListCounterparties(
    { q, limit: PAGE_SIZE, offset },
    { query: { placeholderData: keepPreviousData } },
  )
  const list = data?.status === 200 ? data.data : undefined

  useEffect(() => {
    if (deferred === (q ?? '')) return
    void navigate({ search: { q: deferred || undefined }, replace: true })
  }, [deferred, q, navigate])

  return (
    <section className="flex max-w-5xl flex-col gap-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h1 className="text-3xl font-bold">{t('nav.counterparties')}</h1>
          <p className="text-muted-foreground">{t('pages.counterparties')}</p>
        </div>
        <Link to="/counterparties/new" className={buttonVariants()}>
          <Plus aria-hidden />
          {t('counterparties.add')}
        </Link>
      </header>
      <Input
        type="search"
        className="max-w-md"
        aria-label={t('counterparties.search')}
        placeholder={t('counterparties.search')}
        value={query}
        onChange={(event) => {
          setQuery(event.target.value)
        }}
      />
      {isPending ? (
        <p className="text-sm text-muted-foreground">{t('counterparties.loading')}</p>
      ) : isError || !list ? (
        <p className="text-sm text-destructive">{t('counterparties.loadError')}</p>
      ) : list.items.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          {q ? t('counterparties.noResults') : t('counterparties.empty')}
        </p>
      ) : (
        <>
          <div className="overflow-x-auto rounded-xl border bg-card">
            <table className="w-full text-sm">
              <thead className="bg-muted/50 text-left text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">{t('counterparties.columns.name')}</th>
                  <th className="px-3 py-2 font-medium">{t('counterparties.columns.taxId')}</th>
                  <th className="px-3 py-2 font-medium">{t('counterparties.columns.aliases')}</th>
                  <th className="px-3 py-2 font-medium">{t('counterparties.columns.updated')}</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((item) => (
                  <tr key={item.id} className="border-t hover:bg-accent/60">
                    <td className="max-w-72 truncate px-3 py-2">
                      <Link
                        to="/counterparties/$counterpartyId"
                        params={{ counterpartyId: item.id }}
                        className="font-medium hover:underline"
                        title={item.name}
                      >
                        {item.name}
                      </Link>
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap tabular-nums">
                      {item.tax_id ?? '—'}
                    </td>
                    <td
                      className="max-w-72 truncate px-3 py-2 text-muted-foreground"
                      title={item.aliases.join(', ')}
                    >
                      {item.aliases.length > 0 ? item.aliases.join(', ') : '—'}
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      {formatDateTime(item.updated_at, i18n.language)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination
            offset={offset}
            count={list.items.length}
            total={list.total}
            onPage={(step) => {
              const next = page + step
              void navigate({ search: (prev) => ({ ...prev, page: next > 1 ? next : undefined }) })
            }}
          />
        </>
      )}
    </section>
  )
}
