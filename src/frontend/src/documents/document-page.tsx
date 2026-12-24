import { Link } from '@tanstack/react-router'
import { ArrowLeft, Download } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { ApiError } from '@/api/client'
import { getGetDocumentFileUrl, useGetDocument } from '@/api/generated/documents/documents'
import type { DocumentDetails } from '@/api/generated/model'
import { useListExports } from '@/api/generated/export/export'
import { useGetDocumentReview } from '@/api/generated/review/review'
import { Button } from '@/components/ui/button'
import { DocumentExtraction, DocumentIssues } from '@/documents/document-data'
import { docTypeLabel, formatDateTime, formatFileSize } from '@/documents/format'
import { DeleteDocumentButton } from '@/documents/delete-document-button'
import { RerunButton } from '@/documents/rerun-button'
import { StatusBadge } from '@/documents/status-badge'
import { JobStatusBadge } from '@/export/job-status-badge'
import { DocumentPreview } from '@/review/document-preview'

export function DocumentPage({ documentId }: { documentId: string }) {
  const { t } = useTranslation()
  const { data, isPending, error } = useGetDocument(documentId)
  const document = data?.status === 200 ? data.data : undefined

  return (
    <section className="flex flex-col gap-6">
      <Link
        to="/documents"
        className="inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="size-4" aria-hidden />
        {t('document.back')}
      </Link>
      {isPending ? (
        <p className="text-sm text-muted-foreground">{t('document.loading')}</p>
      ) : !document ? (
        <p className="text-sm text-destructive">
          {error instanceof ApiError && error.status === 404
            ? t('document.notFound')
            : t('document.loadError')}
        </p>
      ) : (
        <DocumentView document={document} />
      )}
    </section>
  )
}

function DocumentView({ document }: { document: DocumentDetails }) {
  const { t, i18n } = useTranslation()
  const facts: [string, string][] = [
    [t('document.fields.source'), t(`documents.source.${document.source}`)],
    [t('document.fields.received'), formatDateTime(document.created_at, i18n.language)],
    [t('document.fields.size'), formatFileSize(document.size_bytes, i18n.language)],
  ]
  if (document.page_count !== null) {
    facts.push([t('document.fields.pages'), String(document.page_count)])
  }
  if (document.doc_type !== null) {
    facts.push([t('document.fields.type'), docTypeLabel(t, document.doc_type)])
  }

  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <div className="flex flex-col gap-6">
        <header className="flex flex-col gap-3">
          <h1 className="text-2xl font-semibold break-all">{document.filename}</h1>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={document.status} />
            {document.status === 'failed' && <RerunButton documentId={document.id} />}
          </div>
          <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm">
            {facts.map(([label, value]) => (
              <div key={label} className="contents">
                <dt className="text-muted-foreground">{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          <div className="flex flex-wrap gap-2">
            <ReviewLink documentId={document.id} />
            {document.doc_type === 'contract' && (
              <Button asChild variant="outline" size="sm">
                <Link to="/contracts/$documentId" params={{ documentId: document.id }}>
                  {t('document.openContract')}
                </Link>
              </Button>
            )}
            <Button asChild variant="outline" size="sm">
              <a href={`${getGetDocumentFileUrl(document.id)}?download=true`}>
                <Download aria-hidden />
                {t('document.download')}
              </a>
            </Button>
            <DeleteDocumentButton
              documentId={document.id}
              filename={document.filename}
              status={document.status}
            />
          </div>
        </header>
        <DocumentIssues document={document} />
        <History document={document} />
        <Exports documentId={document.id} />
        <DocumentExtraction document={document} />
      </div>
      <div className="xl:sticky xl:top-8 xl:h-[calc(100svh-4rem)]">
        <DocumentPreview
          documentId={document.id}
          mimeType={document.mime_type}
          filename={document.filename}
        />
      </div>
    </div>
  )
}

function ReviewLink({ documentId }: { documentId: string }) {
  const { t } = useTranslation()
  // 404 means the document has no review (yet), which is not an error here.
  const { data } = useGetDocumentReview(documentId, { query: { retry: false } })
  const review = data?.status === 200 ? data.data : undefined
  if (!review) return null
  return (
    <Button asChild size="sm">
      <Link to="/review/$reviewId" params={{ reviewId: review.id }}>
        {review.status === 'pending' ? t('document.openReview') : t('document.viewReview')}
      </Link>
    </Button>
  )
}

function History({ document }: { document: DocumentDetails }) {
  const { t, i18n } = useTranslation()
  return (
    <div className="flex flex-col gap-2">
      <h2 className="text-lg font-semibold">{t('document.history')}</h2>
      <ol className="flex flex-col gap-2 text-sm">
        {document.history.map((change, index) => (
          <li key={index} className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className="w-40 shrink-0 text-muted-foreground tabular-nums">
              {formatDateTime(change.at, i18n.language)}
            </span>
            <StatusBadge status={change.to_status} live={false} />
            {change.reason && <span className="text-muted-foreground">{change.reason}</span>}
          </li>
        ))}
      </ol>
    </div>
  )
}

function Exports({ documentId }: { documentId: string }) {
  const { t, i18n } = useTranslation()
  const { data } = useListExports({ document_id: documentId })
  const jobs = data?.status === 200 ? data.data.items : []
  if (jobs.length === 0) return null
  return (
    <div className="flex flex-col gap-2">
      <h2 className="text-lg font-semibold">{t('document.exports')}</h2>
      <ul className="flex flex-col gap-2 text-sm">
        {jobs.map((job) => (
          <li key={job.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className="font-medium">{job.target_name}</span>
            <JobStatusBadge status={job.status} />
            {job.completed_at && (
              <span className="text-muted-foreground tabular-nums">
                {formatDateTime(job.completed_at, i18n.language)}
              </span>
            )}
            {job.error && <span className="text-destructive">{job.error}</span>}
          </li>
        ))}
      </ul>
      <Link to="/exports" className="w-fit text-sm text-primary hover:underline">
        {t('document.allExports')}
      </Link>
    </div>
  )
}
