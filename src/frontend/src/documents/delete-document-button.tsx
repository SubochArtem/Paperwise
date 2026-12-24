import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'
import { Trash2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { getGetDocumentQueryKey, useDeleteDocument } from '@/api/generated/documents/documents'
import type { DocumentStatus } from '@/api/generated/model'
import { useCurrentUser } from '@/auth/session'
import { Button } from '@/components/ui/button'

const IN_PROCESSING: DocumentStatus[] = ['received', 'extracting', 'validating']
const DECIDED: DocumentStatus[] = ['approved', 'exported']

export function DeleteDocumentButton({
  documentId,
  filename,
  status,
}: {
  documentId: string
  filename: string
  status: DocumentStatus
}) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const user = useCurrentUser()
  const remove = useDeleteDocument({
    mutation: {
      onSuccess: async () => {
        await navigate({ to: '/documents' })
        queryClient.removeQueries({ queryKey: getGetDocumentQueryKey(documentId) })
        // Reviews, exports, contracts and the dashboard all lose the document's rows.
        await queryClient.invalidateQueries()
      },
    },
  })
  const processing = IN_PROCESSING.includes(status)

  function confirmDelete() {
    const lines = [t('document.delete.confirm', { name: filename })]
    if (DECIDED.includes(status)) lines.push(t('document.delete.decidedWarning'))
    if (user?.role === 'demo') lines.push(t('document.delete.quotaWarning'))
    if (window.confirm(lines.join('\n\n'))) remove.mutate({ documentId })
  }

  return (
    <>
      <Button
        type="button"
        variant="outline"
        size="sm"
        disabled={processing || remove.isPending}
        title={processing ? t('document.delete.processing') : undefined}
        onClick={confirmDelete}
      >
        <Trash2 aria-hidden />
        {remove.isPending ? t('document.delete.deleting') : t('document.delete.action')}
      </Button>
      {remove.isError && (
        <p role="alert" className="w-full text-sm text-destructive">
          {t('document.delete.failed')}
        </p>
      )}
    </>
  )
}
