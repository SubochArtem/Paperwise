import { createFileRoute, Link } from '@tanstack/react-router'
import { useTranslation } from 'react-i18next'
import { useListDocuments } from '@/api/generated/documents/documents'
import { DocumentsTable } from '@/documents/documents-table'
import { UploadDropzone } from '@/documents/upload-dropzone'

const RECENT_LIMIT = 10

export const Route = createFileRoute('/')({
  component: InboxPage,
})

function InboxPage() {
  const { t } = useTranslation()
  const { data, isPending, isError } = useListDocuments({ limit: RECENT_LIMIT })
  const documents = data?.status === 200 ? data.data.items : []

  return (
    <section className="flex max-w-5xl flex-col gap-6">
      <header className="flex flex-col gap-1">
        <h1 className="text-3xl font-bold">{t('nav.inbox')}</h1>
        <p className="text-muted-foreground">{t('pages.inbox')}</p>
      </header>
      <UploadDropzone />
      <div className="flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold">{t('inbox.recent')}</h2>
          <Link to="/documents" className="text-sm text-primary hover:underline">
            {t('inbox.viewAll')}
          </Link>
        </div>
        {isPending ? (
          <p className="text-sm text-muted-foreground">{t('documents.loading')}</p>
        ) : isError ? (
          <p className="text-sm text-destructive">{t('documents.loadError')}</p>
        ) : documents.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t('documents.empty')}</p>
        ) : (
          <DocumentsTable documents={documents} />
        )}
      </div>
    </section>
  )
}
