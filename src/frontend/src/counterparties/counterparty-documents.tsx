import { keepPreviousData } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useListCounterpartyDocuments } from '@/api/generated/counterparties/counterparties'
import { getGetDocumentFileUrl } from '@/api/generated/documents/documents'
import { Pagination } from '@/components/pagination'
import { formatDateTime } from '@/documents/format'
import { formatAmount } from '@/lib/format'

const PAGE_SIZE = 20
const SYSTEM_APPROVER = 'system'

export function CounterpartyDocuments({ counterpartyId }: { counterpartyId: string }) {
  const { t, i18n } = useTranslation()
  const [page, setPage] = useState(1)
  const offset = (page - 1) * PAGE_SIZE
  const { data, isPending, isError } = useListCounterpartyDocuments(
    counterpartyId,
    { limit: PAGE_SIZE, offset },
    { query: { placeholderData: keepPreviousData } },
  )
  const list = data?.status === 200 ? data.data : undefined

  if (isPending) {
    return <p className="text-sm text-muted-foreground">{t('counterparties.loading')}</p>
  }
  if (isError || !list) {
    return <p className="text-sm text-destructive">{t('counterparties.history.loadError')}</p>
  }
  if (list.items.length === 0) {
    return <p className="text-sm text-muted-foreground">{t('counterparties.history.empty')}</p>
  }
  return (
    <div className="flex flex-col gap-3">
      <div className="overflow-x-auto rounded-xl border bg-card">
        <table className="w-full text-sm">
          <thead className="bg-muted/50 text-left text-muted-foreground">
            <tr>
              <th className="px-3 py-2 font-medium">{t('counterparties.history.columns.file')}</th>
              <th className="px-3 py-2 font-medium">
                {t('counterparties.history.columns.number')}
              </th>
              <th className="px-3 py-2 font-medium">{t('counterparties.history.columns.date')}</th>
              <th className="px-3 py-2 text-right font-medium">
                {t('counterparties.history.columns.total')}
              </th>
              <th className="px-3 py-2 font-medium">
                {t('counterparties.history.columns.approved')}
              </th>
            </tr>
          </thead>
          <tbody>
            {list.items.map((item) => (
              <tr key={item.document_id} className="border-t">
                <td className="max-w-64 truncate px-3 py-2">
                  <a
                    href={getGetDocumentFileUrl(item.document_id)}
                    target="_blank"
                    rel="noreferrer"
                    className="font-medium hover:underline"
                    title={item.filename ?? undefined}
                  >
                    {item.filename ?? item.document_id}
                  </a>
                </td>
                <td className="px-3 py-2">{item.invoice_number ?? '—'}</td>
                <td className="px-3 py-2 whitespace-nowrap">{item.issue_date ?? '—'}</td>
                <td className="px-3 py-2 text-right whitespace-nowrap tabular-nums">
                  {formatAmount(item.gross_total, item.currency, i18n.language)}
                </td>
                <td className="px-3 py-2 whitespace-nowrap">
                  {formatDateTime(item.approved_at, i18n.language)}
                  <span className="text-muted-foreground">
                    {' · '}
                    {item.approved_by === SYSTEM_APPROVER
                      ? t('counterparties.history.auto')
                      : t('counterparties.history.manual')}
                  </span>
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
        onPage={(next) => {
          setPage(page + next)
        }}
      />
    </div>
  )
}
