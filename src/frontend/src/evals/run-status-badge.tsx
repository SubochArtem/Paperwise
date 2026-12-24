import { useTranslation } from 'react-i18next'
import type { RunStatus } from '@/api/generated/model'

const styles: Record<RunStatus, string> = {
  running: 'bg-info text-info-foreground',
  completed: 'bg-success text-success-foreground',
  failed: 'bg-danger text-danger-foreground',
}

export function RunStatusBadge({ status }: { status: RunStatus }) {
  const { t } = useTranslation()
  return (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${styles[status]}`}>
      {t(`evals.status.${status}`)}
    </span>
  )
}
