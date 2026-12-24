import { LoaderCircle } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import type { DocumentStatus } from '@/api/generated/model'
import { Badge } from '@/components/ui/badge'

type BadgeVariant = 'attention' | 'success' | 'info' | 'danger' | 'outline'

const variants: Record<DocumentStatus, BadgeVariant> = {
  received: 'outline',
  extracting: 'outline',
  validating: 'outline',
  needs_review: 'attention',
  approved: 'success',
  exported: 'info',
  rejected: 'danger',
  failed: 'danger',
}

const inProgress = new Set<DocumentStatus>(['received', 'extracting', 'validating'])

// `live` = the document's current status; past statuses in a history are not in progress.
export function StatusBadge({ status, live = true }: { status: DocumentStatus; live?: boolean }) {
  const { t } = useTranslation()
  return (
    <Badge variant={variants[status]}>
      {live && inProgress.has(status) && <LoaderCircle className="animate-spin" aria-hidden />}
      {t(`documents.status.${status}`)}
    </Badge>
  )
}
