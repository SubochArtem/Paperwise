import { keepPreviousData } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { useTranslation } from 'react-i18next'
import { ReviewStatus } from '@/api/generated/model'
import { useListReviews } from '@/api/generated/review/review'
import { Button } from '@/components/ui/button'
import { formatDateTime } from '@/documents/format'
import { formatAmount } from '@/lib/format'

const PAGE_SIZE = 25
const statuses = Object.values(ReviewStatus)

interface ReviewSearch {
  status?: ReviewStatus
  page?: number
}

function validateSearch(search: Record<string, unknown>): ReviewSearch {
  const status = statuses.find((s) => s === search.status && s !== 'pending')
  const page = Number(search.page)
  return { status, page: Number.isInteger(page) && page > 1 ? page : undefined }
}

export const Route = createFileRoute('/review/')({
  validateSearch,
  component: ReviewQueuePage,
})

function ReviewQueuePage() {
  const { t, i18n } = useTranslation()
  const { status = 'pending', page = 1 } = Route.useSearch()
  const navigate = Route.useNavigate()
  const offset = (page - 1) * PAGE_SIZE
  const { data, isPending, isError } = useListReviews(
    { status, limit: PAGE_SIZE, offset },
    { query: { placeholderData: keepPreviousData } },
  )
  const list = data?.status === 200 ? data.data : undefined
  const total = list?.total ?? 0
  const pending = status === 'pending'

  const goToPage = (next: number) => {
    void navigate({ search: (prev) => ({ ...prev, page: next > 1 ? next : undefined }) })
  }

  return (
    <section className="flex max-w-5xl flex-col gap-6">
      <header className="flex flex-col gap-1">
        <h1 className="text-3xl font-bold">{t('nav.review')}</h1>
        <p className="text-muted-foreground">{t('pages.review')}</p>
      </header>
      <div role="group" aria-label={t('review.tabs.label')} className="flex gap-2">
        {statuses.map((value) => (
          <Button
            key={value}
            size="sm"
            variant={value === status ? 'secondary' : 'outline'}
            aria-pressed={value === status}
            onClick={() => {
              void navigate({ search: { status: value === 'pending' ? undefined : value } })
            }}
          >
            {t(`review.tabs.${value}`)}
          </Button>
        ))}
      </div>
      {isPending ? (
        <p className="text-sm text-muted-foreground">{t('review.loading')}</p>
      ) : isError ? (
        <p className="text-sm text-destructive">{t('review.loadError')}</p>
      ) : !list || list.items.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t(`review.empty.${status}`)}</p>
      ) : (
        <>
          <div className="overflow-x-auto rounded-xl border bg-card">
            <table className="w-full text-sm">
              <thead className="bg-muted/50 text-left text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">{t('review.columns.file')}</th>
                  <th className="px-3 py-2 font-medium">{t('review.columns.supplier')}</th>
                  <th className="px-3 py-2 font-medium">{t('review.columns.number')}</th>
                  <th className="px-3 py-2 text-right font-medium">{t('review.columns.total')}</th>
                  <th className="px-3 py-2 font-medium">
                    {pending ? t('review.columns.created') : t('review.columns.completed')}
                  </th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((item) => {
                  const date = pending ? item.created_at : (item.completed_at ?? item.created_at)
                  return (
                    <tr key={item.id} className="border-t hover:bg-accent/60">
                      <td className="max-w-72 truncate px-3 py-2">
                        <Link
                          to="/review/$reviewId"
                          params={{ reviewId: item.id }}
                          className="font-medium hover:underline"
                          title={item.filename ?? undefined}
                        >
                          {item.filename ?? item.id}
                        </Link>
                      </td>
                      <td className="max-w-64 truncate px-3 py-2">{item.supplier_name ?? '—'}</td>
                      <td className="px-3 py-2">{item.invoice_number ?? '—'}</td>
                      <td className="px-3 py-2 text-right whitespace-nowrap tabular-nums">
                        {formatAmount(item.gross_total, item.currency, i18n.language)}
                      </td>
                      <td className="px-3 py-2 whitespace-nowrap">
                        {formatDateTime(date, i18n.language)}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <nav className="flex items-center justify-end gap-3 text-sm">
            <span className="text-muted-foreground">
              {t('review.pagination.range', {
                from: offset + 1,
                to: offset + list.items.length,
                total,
              })}
            </span>
            <Button
              size="sm"
              variant="outline"
              disabled={page <= 1}
              onClick={() => {
                goToPage(page - 1)
              }}
            >
              {t('review.pagination.previous')}
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={offset + list.items.length >= total}
              onClick={() => {
                goToPage(page + 1)
              }}
            >
              {t('review.pagination.next')}
            </Button>
          </nav>
        </>
      )}
    </section>
  )
}
