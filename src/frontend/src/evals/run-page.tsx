import { Link } from '@tanstack/react-router'
import { Fragment, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useGetEvalRun } from '@/api/generated/evals/evals'
import type { EvalResultOut, EvalRunDetail, GroupMetrics } from '@/api/generated/model'
import { Button } from '@/components/ui/button'
import { formatCost, formatPercent } from '@/dashboard/format'
import { formatDateTime } from '@/documents/format'
import { datasetName, type MetricKey, formatMs, formatRate, hasProblem } from '@/evals/metrics'
import { RunStatusBadge } from '@/evals/run-status-badge'

const RUNNING_POLL_MS = 3000

export function RunPage({ runId }: { runId: string }) {
  const { t } = useTranslation()
  const { data, isPending, isError } = useGetEvalRun(runId, {
    query: {
      refetchInterval: (query) =>
        query.state.data?.status === 200 && query.state.data.data.status === 'running'
          ? RUNNING_POLL_MS
          : false,
    },
  })
  const run = data?.status === 200 ? data.data : undefined

  return (
    <section className="flex max-w-6xl flex-col gap-6">
      <Link to="/evals" className="text-sm text-muted-foreground hover:underline">
        ← {t('nav.evals')}
      </Link>
      {isPending ? (
        <p className="text-sm text-muted-foreground">{t('evals.loading')}</p>
      ) : data?.status === 404 ? (
        <p className="text-sm text-muted-foreground">{t('evals.notFound')}</p>
      ) : isError || !run ? (
        <p className="text-sm text-destructive">{t('evals.loadError')}</p>
      ) : (
        <Details run={run} />
      )}
    </section>
  )
}

function Details({ run }: { run: EvalRunDetail }) {
  const { t, i18n } = useTranslation()
  const language = i18n.language
  const { summary } = run
  const tiles: { key: MetricKey; value: string; hint?: string }[] = summary
    ? [
        { key: 'field_accuracy', value: formatRate(summary.field_accuracy, language) },
        { key: 'exact_match_rate', value: formatRate(summary.exact_match_rate, language) },
        {
          key: 'stp_rate',
          value: formatRate(summary.stp_rate, language),
          hint: t('evals.tiles.stpCeiling', {
            value: formatRate(summary.expected_stp_rate, language),
          }),
        },
        {
          key: 'unsafe_auto',
          value: String(summary.unsafe_auto),
          hint: t('evals.tiles.unsafeHint'),
        },
        { key: 'doc_type_accuracy', value: formatPercent(summary.doc_type_accuracy, language) },
        {
          key: 'issue_recall',
          value: formatRate(summary.issue_recall, language),
          hint: t('evals.tiles.recallHint', {
            detected: summary.detected_issues,
            expected: summary.expected_issues,
          }),
        },
        {
          key: 'cost_per_document',
          value: formatCost(summary.cost_per_document, language),
          hint: t('evals.tiles.costTotal', { value: formatCost(summary.total_cost, language) }),
        },
        {
          key: 'latency_ms_mean',
          value: formatMs(summary.latency_ms_mean, language),
          hint: t('evals.tiles.latencyP95', { value: formatMs(summary.latency_ms_p95, language) }),
        },
      ]
    : []

  return (
    <>
      <header className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-3xl font-bold">{run.label ?? run.model}</h1>
          <RunStatusBadge status={run.status} />
        </div>
        <p className="text-sm text-muted-foreground">
          {run.model} · {run.prompt_version} · {datasetName(run.dataset)} ·{' '}
          {t('evals.samples', { count: run.sample_count })} ·{' '}
          {formatDateTime(run.started_at, language)}
        </p>
        {run.error ? <p className="text-sm text-destructive">{run.error}</p> : null}
      </header>
      {summary ? (
        <>
          <dl className="grid grid-cols-2 gap-3 md:grid-cols-4">
            {tiles.map((tile) => (
              <div key={tile.key} className="flex flex-col gap-1 rounded-xl border bg-card p-4">
                <dt className="text-sm text-muted-foreground">{t(`evals.metric.${tile.key}`)}</dt>
                <dd className="text-2xl font-semibold tabular-nums">{tile.value}</dd>
                {tile.hint ? <dd className="text-xs text-muted-foreground">{tile.hint}</dd> : null}
              </div>
            ))}
          </dl>
          <div className="grid gap-4 md:grid-cols-2">
            <Variants by={summary.by_variant} />
            <Counts
              title={t('evals.fieldErrors.title')}
              empty={t('evals.fieldErrors.empty')}
              counts={summary.field_errors}
            />
            <Counts
              title={t('evals.missed.title')}
              empty={t('evals.missed.empty')}
              counts={summary.missed_issues}
              rules
            />
            <Counts
              title={t('evals.unexpected.title')}
              empty={t('evals.unexpected.empty')}
              counts={summary.unexpected_issues ?? {}}
              rules
            />
          </div>
        </>
      ) : run.status === 'running' ? (
        <p className="text-sm text-muted-foreground">{t('evals.inProgress')}</p>
      ) : null}
      <Results results={run.results} />
    </>
  )
}

function Variants({ by }: { by: Record<string, GroupMetrics> }) {
  const { t, i18n } = useTranslation()
  const rows = Object.entries(by)
  return (
    <div className="flex flex-col gap-3 rounded-xl border bg-card p-4">
      <h2 className="font-medium">{t('evals.variants.title')}</h2>
      <table className="w-full text-sm">
        <thead className="text-left text-muted-foreground">
          <tr>
            <th className="py-1 font-medium">{t('evals.variants.variant')}</th>
            <th className="py-1 text-right font-medium">{t('evals.columns.samples')}</th>
            <th className="py-1 text-right font-medium">{t('evals.columns.fields')}</th>
            <th className="py-1 text-right font-medium">{t('evals.columns.exact')}</th>
            <th className="py-1 text-right font-medium">{t('evals.columns.stp')}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([variant, m]) => (
            <tr key={variant} className="border-t">
              <td className="py-1">{variant}</td>
              <td className="py-1 text-right tabular-nums">{m.samples}</td>
              <td className="py-1 text-right tabular-nums">
                {formatRate(m.field_accuracy, i18n.language)}
              </td>
              <td className="py-1 text-right tabular-nums">
                {formatRate(m.exact_match_rate, i18n.language)}
              </td>
              <td className="py-1 text-right tabular-nums">
                {formatRate(m.stp_rate, i18n.language)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

interface CountsProps {
  title: string
  empty: string
  counts: Record<string, number>
  rules?: boolean
}

function Counts({ title, empty, counts, rules = false }: CountsProps) {
  const { t, i18n } = useTranslation()
  const rows = Object.entries(counts).sort((a, b) => b[1] - a[1])
  const peak = Math.max(1, ...rows.map(([, count]) => count))
  return (
    <div className="flex flex-col gap-3 rounded-xl border bg-card p-4">
      <h2 className="font-medium">{title}</h2>
      {rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">{empty}</p>
      ) : (
        <ul className="flex max-h-72 flex-col gap-2 overflow-y-auto">
          {rows.map(([key, count]) => (
            <li key={key} className="grid grid-cols-[1fr_auto] items-center gap-x-3">
              <span className="truncate font-mono text-xs" title={key}>
                {rules && i18n.exists(`dashboard.issues.rule.${key}`)
                  ? t(`dashboard.issues.rule.${key}` as 'dashboard.issues.empty')
                  : key}
              </span>
              <span className="text-sm text-muted-foreground tabular-nums">{count}</span>
              <div className="col-span-2 h-1.5 rounded-full bg-muted">
                <div
                  className="h-full rounded-full bg-chart-4"
                  style={{ width: `${String((count / peak) * 100)}%` }}
                />
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function variantOf(result: EvalResultOut): string {
  const variant = result.attributes.variant
  return typeof variant === 'string' ? variant : (result.input_mode ?? '—')
}

function Results({ results }: { results: EvalResultOut[] }) {
  const { t, i18n } = useTranslation()
  const [onlyProblems, setOnlyProblems] = useState(true)
  const [open, setOpen] = useState<string | null>(null)
  const shown = onlyProblems ? results.filter(hasProblem) : results

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">{t('evals.results.title')}</h2>
        <div role="group" aria-label={t('evals.results.filterLabel')} className="flex gap-2">
          {[true, false].map((value) => (
            <Button
              key={String(value)}
              size="sm"
              variant={value === onlyProblems ? 'secondary' : 'outline'}
              aria-pressed={value === onlyProblems}
              onClick={() => {
                setOnlyProblems(value)
              }}
            >
              {value ? t('evals.results.problems') : t('evals.results.all')}
            </Button>
          ))}
        </div>
      </div>
      {shown.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          {results.length === 0 ? t('evals.results.empty') : t('evals.results.noProblems')}
        </p>
      ) : (
        <div className="overflow-x-auto rounded-xl border bg-card">
          <table className="w-full text-sm">
            <thead className="bg-muted/50 text-left text-muted-foreground">
              <tr>
                <th className="px-3 py-2 font-medium">{t('evals.results.sample')}</th>
                <th className="px-3 py-2 font-medium">{t('evals.variants.variant')}</th>
                <th className="px-3 py-2 text-right font-medium">{t('evals.columns.fields')}</th>
                <th className="px-3 py-2 font-medium">{t('evals.results.decision')}</th>
                <th className="px-3 py-2 text-right font-medium">{t('evals.results.errors')}</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((result) => {
                const expanded = open === result.sample_id
                return (
                  <Fragment key={result.sample_id}>
                    <tr
                      className="cursor-pointer border-t hover:bg-accent/60"
                      onClick={() => {
                        setOpen(expanded ? null : result.sample_id)
                      }}
                    >
                      <td className="px-3 py-2">
                        <button
                          type="button"
                          aria-expanded={expanded}
                          className="font-medium"
                          title={result.file}
                        >
                          {result.sample_id}
                        </button>
                      </td>
                      <td className="px-3 py-2">{variantOf(result)}</td>
                      <td className="px-3 py-2 text-right tabular-nums">
                        {formatRate(result.field_accuracy, i18n.language)}
                      </td>
                      <td className="px-3 py-2">
                        {result.decision ?? '—'}
                        {result.decision !== result.expected_decision
                          ? ` (${t('evals.results.expected', { value: result.expected_decision })})`
                          : ''}
                      </td>
                      <td className="px-3 py-2 text-right tabular-nums">
                        {result.error ? t('evals.results.failed') : result.field_errors.length}
                      </td>
                    </tr>
                    {expanded ? (
                      <tr className="border-t bg-muted/20">
                        <td colSpan={5} className="px-3 py-3">
                          <ResultDetails result={result} />
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function ResultDetails({ result }: { result: EvalResultOut }) {
  const { t } = useTranslation()
  return (
    <div className="flex flex-col gap-3 text-sm">
      {result.error ? <p className="text-destructive">{result.error}</p> : null}
      {result.field_errors.length > 0 ? (
        <table className="w-full">
          <thead className="text-left text-muted-foreground">
            <tr>
              <th className="py-1 font-medium">{t('evals.results.field')}</th>
              <th className="py-1 font-medium">{t('evals.results.expectedValue')}</th>
              <th className="py-1 font-medium">{t('evals.results.actualValue')}</th>
            </tr>
          </thead>
          <tbody>
            {result.field_errors.map((error) => (
              <tr key={error.path} className="border-t">
                <td className="py-1 pr-3 font-mono text-xs">{error.path}</td>
                <td className="py-1 pr-3">{error.expected ?? '—'}</td>
                <td className="py-1">{error.actual ?? '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      {result.missed_issues.length > 0 ? (
        <p>
          <span className="text-muted-foreground">{t('evals.results.missed')}: </span>
          <span className="font-mono text-xs">{result.missed_issues.join(', ')}</span>
        </p>
      ) : null}
      {result.unexpected_issues.length > 0 ? (
        <p>
          <span className="text-muted-foreground">{t('evals.results.unexpected')}: </span>
          <span className="font-mono text-xs">{result.unexpected_issues.join(', ')}</span>
        </p>
      ) : null}
      <p className="text-xs text-muted-foreground">
        {result.file}
        {result.latency_ms !== null ? ` · ${String(result.latency_ms)} ms` : ''}
      </p>
    </div>
  )
}
