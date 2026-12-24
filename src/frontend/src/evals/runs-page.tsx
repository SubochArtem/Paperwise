import { keepPreviousData } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useListEvalRuns } from '@/api/generated/evals/evals'
import type { EvalRunOut } from '@/api/generated/model'
import { Pagination } from '@/components/pagination'
import { buttonVariants } from '@/components/ui/button'
import { formatDateTime } from '@/documents/format'
import { datasetName, formatRate } from '@/evals/metrics'
import { RunStatusBadge } from '@/evals/run-status-badge'

const PAGE_SIZE = 25
const RUNNING_POLL_MS = 3000

interface Props {
  page: number
  onPage: (page: number) => void
}

export function RunsPage({ page, onPage }: Props) {
  const { t, i18n } = useTranslation()
  const [selected, setSelected] = useState<string[]>([])
  const offset = (page - 1) * PAGE_SIZE
  const { data, isPending, isError } = useListEvalRuns(
    { limit: PAGE_SIZE, offset },
    {
      query: {
        placeholderData: keepPreviousData,
        refetchInterval: (query) =>
          query.state.data?.status === 200 &&
          query.state.data.data.items.some((run) => run.status === 'running')
            ? RUNNING_POLL_MS
            : false,
      },
    },
  )
  const list = data?.status === 200 ? data.data : undefined

  function toggle(id: string) {
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }

  // The older run is the baseline.
  const pair = list?.items
    .filter((run) => selected.includes(run.id))
    .sort((a, b) => a.started_at.localeCompare(b.started_at))
  const [baseRun, otherRun] = pair ?? []

  return (
    <section className="flex max-w-6xl flex-col gap-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h1 className="text-3xl font-bold">{t('nav.evals')}</h1>
          <p className="text-muted-foreground">{t('pages.evals')}</p>
        </div>
        {baseRun && otherRun ? (
          <Link
            to="/evals/compare"
            search={{ base: baseRun.id, other: otherRun.id }}
            className={buttonVariants()}
          >
            {t('evals.compare')}
          </Link>
        ) : (
          <span className="text-sm text-muted-foreground">{t('evals.compareHint')}</span>
        )}
      </header>
      {isPending ? (
        <p className="text-sm text-muted-foreground">{t('evals.loading')}</p>
      ) : isError || !list ? (
        <p className="text-sm text-destructive">{t('evals.loadError')}</p>
      ) : list.items.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t('evals.empty')}</p>
      ) : (
        <>
          <div className="overflow-x-auto rounded-xl border bg-card">
            <table className="w-full text-sm">
              <thead className="bg-muted/50 text-left text-muted-foreground">
                <tr>
                  <th className="w-10 px-3 py-2" />
                  <th className="px-3 py-2 font-medium">{t('evals.columns.run')}</th>
                  <th className="px-3 py-2 font-medium">{t('evals.columns.dataset')}</th>
                  <th className="px-3 py-2 font-medium">{t('evals.columns.status')}</th>
                  <th className="px-3 py-2 text-right font-medium">{t('evals.columns.samples')}</th>
                  <th className="px-3 py-2 text-right font-medium">{t('evals.columns.fields')}</th>
                  <th className="px-3 py-2 text-right font-medium">{t('evals.columns.exact')}</th>
                  <th className="px-3 py-2 text-right font-medium">{t('evals.columns.stp')}</th>
                  <th className="px-3 py-2 text-right font-medium">{t('evals.columns.unsafe')}</th>
                  <th className="px-3 py-2 font-medium">{t('evals.columns.started')}</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((run) => (
                  <RunRow
                    key={run.id}
                    run={run}
                    language={i18n.language}
                    checked={selected.includes(run.id)}
                    disabled={selected.length >= 2 && !selected.includes(run.id)}
                    onToggle={() => {
                      toggle(run.id)
                    }}
                  />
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

interface RowProps {
  run: EvalRunOut
  language: string
  checked: boolean
  disabled: boolean
  onToggle: () => void
}

function RunRow({ run, language, checked, disabled, onToggle }: RowProps) {
  const { t } = useTranslation()
  const title = run.label ?? run.model
  return (
    <tr className="border-t hover:bg-accent/60">
      <td className="px-3 py-2">
        <input
          type="checkbox"
          aria-label={t('evals.select', { run: title })}
          checked={checked}
          disabled={disabled}
          onChange={onToggle}
        />
      </td>
      <td className="px-3 py-2">
        <Link to="/evals/$runId" params={{ runId: run.id }} className="font-medium hover:underline">
          {title}
        </Link>
        <div className="text-xs text-muted-foreground">
          {run.model} · {run.prompt_version}
        </div>
      </td>
      <td className="px-3 py-2">{datasetName(run.dataset)}</td>
      <td className="px-3 py-2">
        <RunStatusBadge status={run.status} />
      </td>
      <td className="px-3 py-2 text-right tabular-nums">{run.sample_count}</td>
      <td className="px-3 py-2 text-right tabular-nums">
        {formatRate(run.summary?.field_accuracy ?? null, language)}
      </td>
      <td className="px-3 py-2 text-right tabular-nums">
        {formatRate(run.summary?.exact_match_rate ?? null, language)}
      </td>
      <td className="px-3 py-2 text-right tabular-nums">
        {formatRate(run.summary?.stp_rate ?? null, language)}
      </td>
      <td className="px-3 py-2 text-right tabular-nums">{run.summary?.unsafe_auto ?? '—'}</td>
      <td className="px-3 py-2 whitespace-nowrap">{formatDateTime(run.started_at, language)}</td>
    </tr>
  )
}
