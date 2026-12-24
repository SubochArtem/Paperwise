import { Link } from '@tanstack/react-router'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useGetAnalyticsSummary } from '@/api/generated/analytics/analytics'
import type { AnalyticsSummary, DayVolume } from '@/api/generated/model'
import { useCurrentUser } from '@/auth/session'
import { usePackages, useQuota } from '@/billing/quota'
import { Button } from '@/components/ui/button'
import { periods, type Period } from '@/dashboard/periods'
import {
  formatCost,
  formatDay,
  formatDuration,
  formatPercent,
  formatTime,
} from '@/dashboard/format'

interface Props {
  days: Period
  onDays: (days: Period) => void
}

export function DashboardPage({ days, onDays }: Props) {
  const { t, i18n } = useTranslation()
  const timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone
  const { data, isPending, isError } = useGetAnalyticsSummary({ days, tz: timeZone })
  const summary = data?.status === 200 ? data.data : undefined
  const user = useCurrentUser()
  const quota = useQuota()
  const canBuy = usePackages().enabled

  return (
    <section className="flex max-w-6xl flex-col gap-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h1 className="text-3xl font-bold">{t('nav.dashboard')}</h1>
          <p className="text-muted-foreground">
            {t(user?.role === 'demo' ? 'pages.dashboardDemo' : 'pages.dashboard')}
          </p>
        </div>
        <div role="group" aria-label={t('dashboard.periodLabel')} className="flex gap-2">
          {periods.map((value) => (
            <Button
              key={value}
              size="sm"
              variant={value === days ? 'secondary' : 'outline'}
              aria-pressed={value === days}
              onClick={() => {
                onDays(value)
              }}
            >
              {t('dashboard.period', { count: value })}
            </Button>
          ))}
        </div>
      </header>
      {quota ? (
        <MeterTile
          title={t('dashboard.quota.title')}
          remaining={quota.remaining}
          limit={quota.limit + quota.purchased}
          used={t(quota.purchased > 0 ? 'dashboard.quota.usedPurchased' : 'dashboard.quota.used', {
            used: quota.used,
            limit: quota.limit,
            purchased: quota.purchased,
          })}
          hint={
            canBuy ? (
              <Link to="/billing" className="text-primary hover:underline">
                {t('billing.buyMore')}
              </Link>
            ) : undefined
          }
        />
      ) : null}
      {summary?.demo_daily ? (
        <MeterTile
          title={t('dashboard.demoDaily.title')}
          remaining={summary.demo_daily.remaining}
          limit={summary.demo_daily.limit}
          used={t('dashboard.demoDaily.used', {
            used: summary.demo_daily.used,
            limit: summary.demo_daily.limit,
          })}
          hint={t('dashboard.demoDaily.hint', {
            time: formatTime(summary.demo_daily.resets_at, i18n.language),
          })}
        />
      ) : null}
      {isPending ? (
        <p className="text-sm text-muted-foreground">{t('dashboard.loading')}</p>
      ) : isError || !summary ? (
        <p className="text-sm text-destructive">{t('dashboard.loadError')}</p>
      ) : summary.totals.finished === 0 ? (
        <p className="text-sm text-muted-foreground">{t('dashboard.empty')}</p>
      ) : (
        <Summary summary={summary} />
      )}
    </section>
  )
}

function Summary({ summary }: { summary: AnalyticsSummary }) {
  const { t, i18n } = useTranslation()
  const { totals } = summary
  const language = i18n.language
  const tiles: { key: string; label: string; value: string; hint?: string }[] = [
    {
      key: 'finished',
      label: t('dashboard.tiles.finished'),
      value: String(totals.finished),
      hint: t('dashboard.tiles.finishedHint', {
        approved: totals.approved,
        rejected: totals.rejected,
      }),
    },
    {
      key: 'stp',
      label: t('dashboard.tiles.stp'),
      value: formatPercent(totals.stp_rate, language),
      hint: t('dashboard.tiles.stpHint', { count: totals.auto_approved }),
    },
    // The API sends costs to staff only.
    ...(totals.cost_total === null
      ? []
      : [
          {
            key: 'costTotal',
            label: t('dashboard.tiles.costTotal'),
            value: formatCost(totals.cost_total, language),
          },
          {
            key: 'costAvg',
            label: t('dashboard.tiles.costAvg'),
            value: formatCost(totals.cost_avg, language),
          },
        ]),
    {
      key: 'timeAuto',
      label: t('dashboard.tiles.timeAuto'),
      value: formatDuration(totals.median_seconds_auto, language),
    },
    {
      key: 'timeReviewed',
      label: t('dashboard.tiles.timeReviewed'),
      value: formatDuration(totals.median_seconds_reviewed, language),
      hint:
        totals.avg_corrections === null
          ? undefined
          : t('dashboard.tiles.correctionsHint', {
              count: Number(totals.avg_corrections.toFixed(1)),
            }),
    },
  ]

  return (
    <>
      <dl className="grid grid-cols-2 gap-3 md:grid-cols-3">
        {tiles.map((tile) => (
          <div key={tile.key} className="flex flex-col gap-1 rounded-xl border bg-card p-4">
            <dt className="text-sm text-muted-foreground">{tile.label}</dt>
            <dd className="text-3xl font-bold">{tile.value}</dd>
            {tile.hint ? <dd className="text-xs text-muted-foreground">{tile.hint}</dd> : null}
          </div>
        ))}
      </dl>
      <VolumeChart daily={summary.daily} />
      <TopIssues issues={summary.top_issues} />
    </>
  )
}

interface MeterTileProps {
  title: string
  remaining: number
  limit: number
  used: string
  hint?: ReactNode
}

function MeterTile({ title, remaining, limit, used, hint }: MeterTileProps) {
  return (
    <div className="flex flex-col gap-2 rounded-xl border bg-card p-4">
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-sm text-muted-foreground">{title}</span>
        <span className="text-xs text-muted-foreground">{used}</span>
      </div>
      <span className="text-3xl font-bold">{remaining}</span>
      <div
        className="h-2 rounded-full bg-muted"
        role="meter"
        aria-label={title}
        aria-valuemin={0}
        aria-valuemax={limit}
        aria-valuenow={remaining}
      >
        <div
          className="h-full rounded-full bg-primary"
          style={{ width: `${String((remaining / Math.max(1, limit)) * 100)}%` }}
        />
      </div>
      {hint ? <span className="text-xs text-muted-foreground">{hint}</span> : null}
    </div>
  )
}

const segments = [
  { key: 'auto_approved', className: 'bg-chart-1' },
  { key: 'reviewed', className: 'bg-chart-2' },
  { key: 'rejected', className: 'bg-chart-3' },
] as const

function VolumeChart({ daily }: { daily: DayVolume[] }) {
  const { t, i18n } = useTranslation()
  const peak = Math.max(1, ...daily.map((d) => d.auto_approved + d.reviewed + d.rejected))
  return (
    <div className="flex flex-col gap-3 rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-medium">{t('dashboard.volume.title')}</h2>
        <ul className="flex gap-4 text-xs text-muted-foreground">
          {segments.map((segment) => (
            <li key={segment.key} className="flex items-center gap-1.5">
              <span className={`size-2.5 rounded-sm ${segment.className}`} aria-hidden />
              {t(`dashboard.volume.${segment.key}`)}
            </li>
          ))}
        </ul>
      </div>
      <ol className="flex h-40 items-end gap-px" aria-label={t('dashboard.volume.title')}>
        {daily.map((day) => {
          const total = day.auto_approved + day.reviewed + day.rejected
          const label = t('dashboard.volume.day', {
            date: formatDay(day.date, i18n.language),
            auto: day.auto_approved,
            reviewed: day.reviewed,
            rejected: day.rejected,
          })
          return (
            <li
              key={day.date}
              title={label}
              aria-label={label}
              className="flex h-full min-w-0 flex-1 flex-col justify-end"
            >
              <div
                className="mx-auto flex w-full max-w-6 flex-col-reverse gap-0.5 overflow-hidden rounded-t"
                style={{ height: `${String((total / peak) * 100)}%` }}
              >
                {segments.map((segment) =>
                  day[segment.key] > 0 ? (
                    <div
                      key={segment.key}
                      className={segment.className}
                      style={{ flexGrow: day[segment.key] }}
                    />
                  ) : null,
                )}
              </div>
            </li>
          )
        })}
      </ol>
      <div className="flex justify-between text-xs text-muted-foreground">
        <span>{formatDay(daily[0]?.date ?? '1970-01-01', i18n.language)}</span>
        <span>{formatDay(daily[daily.length - 1]?.date ?? '1970-01-01', i18n.language)}</span>
      </div>
    </div>
  )
}

function TopIssues({ issues }: { issues: AnalyticsSummary['top_issues'] }) {
  const { t, i18n } = useTranslation()
  const peak = Math.max(1, ...issues.map((i) => i.count))
  return (
    <div className="flex flex-col gap-3 rounded-xl border bg-card p-4">
      <h2 className="font-medium">{t('dashboard.issues.title')}</h2>
      {issues.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t('dashboard.issues.empty')}</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {issues.map((issue) => (
            <li key={issue.rule_code} className="grid grid-cols-[1fr_auto] items-center gap-x-3">
              <span className="text-sm">
                {i18n.exists(`dashboard.issues.rule.${issue.rule_code}`)
                  ? t(`dashboard.issues.rule.${issue.rule_code}` as 'dashboard.issues.empty')
                  : issue.rule_code}
              </span>
              <span className="text-sm text-muted-foreground tabular-nums">{issue.count}</span>
              <div className="col-span-2 h-2 rounded-full bg-muted">
                <div
                  className="h-full rounded-full bg-chart-4"
                  style={{ width: `${String((issue.count / peak) * 100)}%` }}
                />
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
