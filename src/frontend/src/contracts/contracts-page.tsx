import { keepPreviousData } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useTranslation } from 'react-i18next'
import { useListContracts } from '@/api/generated/contracts/contracts'
import { Pagination } from '@/components/pagination'
import { formatDate } from '@/contracts/format'
import { formatAmount } from '@/lib/format'
import { ContractStateBadge } from '@/contracts/state-badge'

const PAGE_SIZE = 25

export function ContractsPage({ page, onPage }: { page: number; onPage: (page: number) => void }) {
  const { t, i18n } = useTranslation()
  const offset = (page - 1) * PAGE_SIZE
  const { data, isPending, isError } = useListContracts(
    { limit: PAGE_SIZE, offset },
    { query: { placeholderData: keepPreviousData } },
  )
  const list = data?.status === 200 ? data.data : undefined

  return (
    <section className="flex max-w-6xl flex-col gap-6">
      <header className="flex flex-col gap-1">
        <h1 className="text-3xl font-bold">{t('nav.contracts')}</h1>
        <p className="text-muted-foreground">{t('pages.contracts')}</p>
      </header>
      {isPending ? (
        <p className="text-sm text-muted-foreground">{t('contracts.loading')}</p>
      ) : isError || !list ? (
        <p className="text-sm text-destructive">{t('contracts.loadError')}</p>
      ) : list.items.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t('contracts.empty')}</p>
      ) : (
        <>
          <div className="overflow-x-auto rounded-xl border bg-card">
            <table className="w-full text-sm">
              <thead className="bg-muted/50 text-left text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">{t('contracts.columns.contract')}</th>
                  <th className="px-3 py-2 font-medium">{t('contracts.columns.supplier')}</th>
                  <th className="px-3 py-2 font-medium">{t('contracts.columns.customer')}</th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('contracts.columns.amount')}
                  </th>
                  <th className="px-3 py-2 font-medium">{t('contracts.columns.endDate')}</th>
                  <th className="px-3 py-2 font-medium">{t('contracts.columns.state')}</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((item) => (
                  <tr key={item.document_id} className="border-t hover:bg-accent/60">
                    <td className="max-w-72 px-3 py-2">
                      <Link
                        to="/contracts/$documentId"
                        params={{ documentId: item.document_id }}
                        className="font-medium hover:underline"
                      >
                        {item.number
                          ? t('contracts.numbered', { number: item.number })
                          : (item.filename ?? t('contracts.title'))}
                      </Link>
                      {item.subject && (
                        <p className="truncate text-muted-foreground" title={item.subject}>
                          {item.subject}
                        </p>
                      )}
                    </td>
                    <td className="max-w-56 truncate px-3 py-2">{item.supplier_name ?? '—'}</td>
                    <td className="max-w-56 truncate px-3 py-2">{item.customer_name ?? '—'}</td>
                    <td className="px-3 py-2 text-right whitespace-nowrap tabular-nums">
                      {formatAmount(item.total_amount, item.currency, i18n.language)}
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap tabular-nums">
                      {formatDate(item.end_date, i18n.language)}
                      {item.auto_renewal && (
                        <span className="text-muted-foreground"> · {t('contracts.renews')}</span>
                      )}
                    </td>
                    <td className="px-3 py-2">
                      <ContractStateBadge state={item.state} />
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
              onPage(page + step)
            }}
          />
        </>
      )}
    </section>
  )
}
