import { keepPreviousData, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { getGetDocumentFileUrl } from '@/api/generated/documents/documents'
import {
  getListExportsQueryKey,
  useListExports,
  useRetryExport,
} from '@/api/generated/export/export'
import type { ExportJobOut, JobStatus } from '@/api/generated/model'
import { Pagination } from '@/components/pagination'
import { Button } from '@/components/ui/button'
import { formatDateTime } from '@/documents/format'
import { DownloadPanel } from '@/export/download-panel'
import { JobStatusBadge } from '@/export/job-status-badge'
import { hasPendingJobs, jobStatuses } from '@/export/jobs'

const PAGE_SIZE = 25
// A job that is not the last of its document finishes without a document status event.
const PENDING_POLL_MS = 3000

interface Props {
  status?: JobStatus
  page: number
  onFilter: (status: JobStatus | undefined) => void
  onPage: (page: number) => void
}

export function ExportsPage({ status, page, onFilter, onPage }: Props) {
  const { t } = useTranslation()
  const offset = (page - 1) * PAGE_SIZE
  const { data, isPending, isError } = useListExports(
    { status: status ? [status] : undefined, limit: PAGE_SIZE, offset },
    {
      query: {
        placeholderData: keepPreviousData,
        refetchInterval: (query) => (hasPendingJobs(query.state.data) ? PENDING_POLL_MS : false),
      },
    },
  )
  const list = data?.status === 200 ? data.data : undefined
  const filters: (JobStatus | undefined)[] = [undefined, ...jobStatuses]

  return (
    <section className="flex max-w-6xl flex-col gap-6">
      <header className="flex flex-col gap-1">
        <h1 className="text-3xl font-bold">{t('nav.exports')}</h1>
        <p className="text-muted-foreground">{t('pages.exports')}</p>
      </header>
      <DownloadPanel />
      <div role="group" aria-label={t('export.jobs.filterLabel')} className="flex gap-2">
        {filters.map((value) => (
          <Button
            key={value ?? 'all'}
            size="sm"
            variant={value === status ? 'secondary' : 'outline'}
            aria-pressed={value === status}
            onClick={() => {
              onFilter(value)
            }}
          >
            {value ? t(`export.jobs.status.${value}`) : t('export.jobs.all')}
          </Button>
        ))}
      </div>
      {isPending ? (
        <p className="text-sm text-muted-foreground">{t('export.loading')}</p>
      ) : isError || !list ? (
        <p className="text-sm text-destructive">{t('export.jobs.loadError')}</p>
      ) : list.items.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          {status ? t('export.jobs.noResults') : t('export.jobs.empty')}
        </p>
      ) : (
        <>
          <div className="overflow-x-auto rounded-xl border bg-card">
            <table className="w-full text-sm">
              <thead className="bg-muted/50 text-left text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">{t('export.jobs.columns.document')}</th>
                  <th className="px-3 py-2 font-medium">{t('export.jobs.columns.target')}</th>
                  <th className="px-3 py-2 font-medium">{t('export.jobs.columns.status')}</th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('export.jobs.columns.attempts')}
                  </th>
                  <th className="px-3 py-2 font-medium">{t('export.jobs.columns.result')}</th>
                  <th className="px-3 py-2 font-medium">{t('export.jobs.columns.created')}</th>
                  <th className="px-3 py-2">
                    <span className="sr-only">{t('export.jobs.columns.actions')}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((job) => (
                  <JobRow key={job.id} job={job} />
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

function JobRow({ job }: { job: ExportJobOut }) {
  const { t, i18n } = useTranslation()
  const queryClient = useQueryClient()
  const retry = useRetryExport({
    mutation: {
      onSettled: () => queryClient.invalidateQueries({ queryKey: getListExportsQueryKey() }),
    },
  })
  const result = [job.response_status ? `HTTP ${String(job.response_status)}` : null, job.error]
    .filter((part, index, parts) => part && parts.indexOf(part) === index)
    .join(' · ')

  return (
    <tr className="border-t align-top">
      <td className="max-w-56 truncate px-3 py-2">
        <a
          href={getGetDocumentFileUrl(job.document_id)}
          target="_blank"
          rel="noreferrer"
          className="font-medium hover:underline"
          title={job.filename ?? undefined}
        >
          {job.filename ?? job.document_id}
        </a>
      </td>
      <td className="max-w-48 truncate px-3 py-2" title={job.target_name}>
        {job.target_name}
      </td>
      <td className="px-3 py-2">
        <JobStatusBadge status={job.status} />
      </td>
      <td className="px-3 py-2 text-right tabular-nums">{job.attempts}</td>
      <td className="max-w-64 px-3 py-2 break-words text-muted-foreground">
        {result || '—'}
        {retry.isError && (
          <p role="alert" className="text-destructive">
            {t('export.jobs.retryFailed')}
          </p>
        )}
      </td>
      <td className="px-3 py-2 whitespace-nowrap">
        {formatDateTime(job.created_at, i18n.language)}
        {job.completed_at && (
          <div className="text-xs text-muted-foreground">
            {t('export.jobs.completed', {
              date: formatDateTime(job.completed_at, i18n.language),
            })}
          </div>
        )}
      </td>
      <td className="px-3 py-2 text-right">
        {job.status === 'failed' && (
          <Button
            size="sm"
            variant="outline"
            disabled={retry.isPending}
            onClick={() => {
              retry.mutate({ jobId: job.id })
            }}
          >
            {retry.isPending ? t('export.jobs.retrying') : t('export.jobs.retry')}
          </Button>
        )}
      </td>
    </tr>
  )
}
