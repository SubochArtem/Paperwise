import { ExternalLink } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { getGetDocumentFileUrl } from '@/api/generated/documents/documents'

interface Props {
  documentId: string
  mimeType: string | null
  filename: string | null
}

export function DocumentPreview({ documentId, mimeType, filename }: Props) {
  const { t } = useTranslation()
  const url = getGetDocumentFileUrl(documentId)
  const title = filename ?? t('review.preview.title')
  return (
    <div className="flex h-full min-h-[32rem] flex-col overflow-hidden rounded-xl border bg-card">
      <div className="flex items-center justify-between gap-2 border-b bg-muted/50 px-3 py-2 text-sm">
        <span className="truncate font-medium" title={title}>
          {title}
        </span>
        <a
          href={url}
          target="_blank"
          rel="noreferrer"
          className="inline-flex shrink-0 items-center gap-1 text-primary hover:underline"
        >
          <ExternalLink className="size-3.5" aria-hidden />
          {t('review.preview.open')}
        </a>
      </div>
      {mimeType === 'application/pdf' ? (
        // Chromium and Firefox viewers read the fragment: fit to width, no sidebar.
        <iframe src={`${url}#view=FitH&navpanes=0`} title={title} className="flex-1 bg-white" />
      ) : mimeType?.startsWith('image/') ? (
        <div className="flex-1 overflow-auto bg-muted/30 p-2">
          <img src={url} alt={title} className="mx-auto max-w-full" />
        </div>
      ) : (
        <p className="p-4 text-sm text-muted-foreground">{t('review.preview.unsupported')}</p>
      )}
    </div>
  )
}
