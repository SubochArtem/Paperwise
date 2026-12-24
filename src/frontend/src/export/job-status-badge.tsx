import { LoaderCircle } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import type { JobStatus } from '@/api/generated/model'
import { Badge } from '@/components/ui/badge'

const variants = {
  pending: 'outline',
  succeeded: 'success',
  failed: 'danger',
} as const satisfies Record<JobStatus, 'outline' | 'success' | 'danger'>

export function JobStatusBadge({ status }: { status: JobStatus }) {
  const { t } = useTranslation()
  return (
    <Badge variant={variants[status]}>
      {status === 'pending' && <LoaderCircle className="animate-spin" aria-hidden />}
      {t(`export.jobs.status.${status}`)}
    </Badge>
  )
}
