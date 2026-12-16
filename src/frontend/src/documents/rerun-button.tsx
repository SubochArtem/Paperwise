import { useQueryClient } from '@tanstack/react-query'
import { RotateCcw } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { ApiError } from '@/api/client'
import { getListDocumentsQueryKey } from '@/api/generated/documents/documents'
import { useRerunExtraction } from '@/api/generated/extraction/extraction'
import { Button } from '@/components/ui/button'

function isLimitReached(error: unknown): boolean {
  if (!(error instanceof ApiError)) return false
  const body = error.body as { detail?: unknown } | null
  return body?.detail === 'rerun_limit_reached'
}

export function RerunButton({ documentId }: { documentId: string }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const rerun = useRerunExtraction({
    mutation: {
      onSuccess: () => queryClient.invalidateQueries({ queryKey: getListDocumentsQueryKey() }),
    },
  })
  return (
    <span className="inline-flex items-center gap-2">
      <Button
        size="xs"
        variant="outline"
        disabled={rerun.isPending}
        onClick={() => {
          rerun.mutate({ documentId })
        }}
      >
        <RotateCcw />
        {t('documents.rerun.action')}
      </Button>
      {rerun.isError && (
        <span role="alert" className="text-xs text-destructive">
          {isLimitReached(rerun.error)
            ? t('documents.rerun.limitReached')
            : t('documents.rerun.failed')}
        </span>
      )}
    </span>
  )
}
