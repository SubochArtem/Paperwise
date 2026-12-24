import { Link } from '@tanstack/react-router'
import { useTranslation } from 'react-i18next'
import { useGetEvalRun } from '@/api/generated/evals/evals'
import type { EvalRunDetail } from '@/api/generated/model'
import {
  changedSamples,
  type Change,
  formatDelta,
  formatMetric,
  metrics,
  metricValue,
  verdict,
  type Verdict,
} from '@/evals/metrics'

const verdictStyle: Record<Verdict, string> = {
  better: 'text-success-foreground',
  worse: 'text-danger-foreground',
  same: 'text-muted-foreground',
}

interface Props {
  base: string
  other: string
}

export function ComparePage({ base, other }: Props) {
  const { t } = useTranslation()
  const a = useGetEvalRun(base)
  const b = useGetEvalRun(other)
  const runA = a.data?.status === 200 ? a.data.data : undefined
  const runB = b.data?.status === 200 ? b.data.data : undefined

  return (
    <section className="flex max-w-6xl flex-col gap-6">
      <Link to="/evals" className="text-sm text-muted-foreground hover:underline">
        ← {t('nav.evals')}
      </Link>
      <h1 className="text-3xl font-bold">{t('evals.compareTitle')}</h1>
      {a.isPending || b.isPending ? (
        <p className="text-sm text-muted-foreground">{t('evals.loading')}</p>
      ) : !runA || !runB ? (
        <p className="text-sm text-destructive">{t('evals.loadError')}</p>
      ) : (
        <Comparison base={runA} other={runB} />
      )}
    </section>
  )
}

function RunHeading({ run, role }: { run: EvalRunDetail; role: string }) {
  return (
    <th className="px-3 py-2 text-right font-medium">
      <div className="text-xs font-normal text-muted-foreground">{role}</div>
      <Link to="/evals/$runId" params={{ runId: run.id }} className="hover:underline">
        {run.label ?? run.model}
      </Link>
      <div className="text-xs font-normal text-muted-foreground">
        {run.model} · {run.prompt_version}
      </div>
    </th>
  )
}

function Comparison({ base, other }: { base: EvalRunDetail; other: EvalRunDetail }) {
  const { t, i18n } = useTranslation()
  const language = i18n.language
  if (!base.summary || !other.summary) {
    return <p className="text-sm text-muted-foreground">{t('evals.compareUnfinished')}</p>
  }
  const { summary: sa } = base
  const { summary: sb } = other
  const differentDatasets = base.dataset !== other.dataset
  const regressions = changedSamples(base, other)

  return (
    <>
      {differentDatasets ? (
        <p className="text-sm text-warning">{t('evals.differentDatasets')}</p>
      ) : null}
      <div className="overflow-x-auto rounded-xl border bg-card">
        <table className="w-full text-sm">
          <thead className="bg-muted/50 text-left text-muted-foreground">
            <tr>
              <th className="px-3 py-2 font-medium">{t('evals.compareMetric')}</th>
              <RunHeading run={base} role={t('evals.baseline')} />
              <RunHeading run={other} role={t('evals.candidate')} />
              <th className="px-3 py-2 text-right font-medium">{t('evals.delta')}</th>
            </tr>
          </thead>
          <tbody>
            {metrics.map((metric) => {
              const va = metricValue(sa, metric)
              const vb = metricValue(sb, metric)
              const delta = va === null || vb === null ? null : vb - va
              return (
                <tr key={metric.key} className="border-t">
                  <td className="px-3 py-2">{t(`evals.metric.${metric.key}`)}</td>
                  <td className="px-3 py-2 text-right tabular-nums">
                    {formatMetric(va, metric.kind, language)}
                  </td>
                  <td className="px-3 py-2 text-right tabular-nums">
                    {formatMetric(vb, metric.kind, language)}
                  </td>
                  <td
                    className={`px-3 py-2 text-right tabular-nums ${
                      delta === null ? '' : verdictStyle[verdict(delta, metric.better)]
                    }`}
                  >
                    {delta === null ? '—' : formatDelta(delta, metric.kind, language)}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <Regressions regressions={regressions} />
    </>
  )
}

function Regressions({ regressions }: { regressions: Change[] }) {
  const { t } = useTranslation()
  const worse = regressions.filter((c) => c.toErrors > c.fromErrors)
  const better = regressions.filter((c) => c.toErrors < c.fromErrors)
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <SampleList title={t('evals.regressions.worse')} changes={worse} style={verdictStyle.worse} />
      <SampleList
        title={t('evals.regressions.better')}
        changes={better}
        style={verdictStyle.better}
      />
    </div>
  )
}

function SampleList({
  title,
  changes,
  style,
}: {
  title: string
  changes: Change[]
  style: string
}) {
  const { t } = useTranslation()
  return (
    <div className="flex flex-col gap-3 rounded-xl border bg-card p-4">
      <h2 className="font-medium">
        {title} ({changes.length})
      </h2>
      {changes.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t('evals.regressions.none')}</p>
      ) : (
        <ul className="flex max-h-72 flex-col gap-1 overflow-y-auto text-sm">
          {changes.map((change) => (
            <li key={change.sampleId} className="flex justify-between gap-3">
              <span className="font-mono text-xs">{change.sampleId}</span>
              <span className={`tabular-nums ${style}`}>
                {t('evals.regressions.errors', {
                  from: change.fromErrors,
                  to: change.toErrors,
                })}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
