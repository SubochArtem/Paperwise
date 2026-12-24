import { Link } from '@tanstack/react-router'
import { ArrowLeft } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { ReviewDetail } from '@/api/generated/model'
import { Button } from '@/components/ui/button'
import { formatDateTime } from '@/documents/format'
import type { useReviewActions } from '@/review/review-actions'

const REASON_MAX_LENGTH = 500

export function BackLink() {
  const { t } = useTranslation()
  return (
    <Link
      to="/review"
      className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
    >
      <ArrowLeft className="size-4" aria-hidden />
      {t('review.back')}
    </Link>
  )
}

export function CompletedBanner({ detail }: { detail: ReviewDetail }) {
  const { t, i18n } = useTranslation()
  const date = detail.completed_at ? formatDateTime(detail.completed_at, i18n.language) : ''
  const rejected = detail.status === 'rejected'
  return (
    <div
      className={
        rejected
          ? 'rounded-lg bg-danger p-3 text-sm text-danger-foreground'
          : 'rounded-lg bg-success p-3 text-sm text-success-foreground'
      }
    >
      <p className="font-medium">
        {rejected
          ? t('review.completed.rejected', { date })
          : t('review.completed.approved', { date })}
      </p>
      {rejected && detail.rejection_reason && (
        <p>{t('review.completed.reason', { reason: detail.rejection_reason })}</p>
      )}
      {!rejected && detail.corrections.length === 0 && <p>{t('review.completed.noCorrections')}</p>}
    </div>
  )
}

type ReviewActionsState = ReturnType<typeof useReviewActions>

export function ReviewActions({
  actions,
  onApprove,
}: {
  actions: ReviewActionsState
  onApprove: () => void
}) {
  const { t } = useTranslation()
  const [rejecting, setRejecting] = useState(false)
  const [reason, setReason] = useState('')

  return (
    <div className="sticky bottom-0 flex flex-col gap-3 border-t bg-background py-4">
      {actions.error && (
        <p role="alert" className="text-sm text-destructive">
          {t(`review.errors.${actions.error}`)}
        </p>
      )}
      {rejecting ? (
        <form
          className="flex flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            actions.reject(reason.trim())
          }}
        >
          <label htmlFor="reject-reason" className="text-sm font-medium">
            {t('review.actions.reason')}
          </label>
          <textarea
            id="reject-reason"
            autoFocus
            required
            maxLength={REASON_MAX_LENGTH}
            rows={3}
            value={reason}
            onChange={(event) => {
              setReason(event.target.value)
            }}
            className="w-full rounded-lg border border-input bg-card px-2.5 py-1.5 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30"
          />
          <div className="flex gap-2">
            <Button
              type="submit"
              variant="destructive"
              disabled={actions.busy || reason.trim() === ''}
            >
              {actions.rejecting
                ? t('review.actions.rejecting')
                : t('review.actions.confirmReject')}
            </Button>
            <Button
              type="button"
              variant="ghost"
              onClick={() => {
                setRejecting(false)
              }}
            >
              {t('review.actions.cancel')}
            </Button>
          </div>
        </form>
      ) : (
        <div className="flex gap-2">
          <Button type="button" disabled={actions.busy} onClick={onApprove}>
            {actions.approving ? t('review.actions.approving') : t('review.actions.approve')}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={actions.busy}
            onClick={() => {
              setRejecting(true)
            }}
          >
            {t('review.actions.reject')}
          </Button>
        </div>
      )}
    </div>
  )
}
