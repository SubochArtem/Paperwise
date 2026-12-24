import { Link } from '@tanstack/react-router'
import { useTranslation } from 'react-i18next'
import type { DocumentSummary } from '@/api/generated/model'
import { docTypeLabel, formatDateTime, formatFileSize } from '@/documents/format'
import { RerunButton } from '@/documents/rerun-button'
import { StatusBadge } from '@/documents/status-badge'

export function DocumentsTable({ documents }: { documents: DocumentSummary[] }) {
  const { t, i18n } = useTranslation()
  return (
    <div className="overflow-x-auto rounded-xl border bg-card">
      <table className="w-full text-sm">
        <thead className="bg-muted/50 text-left text-muted-foreground">
          <tr>
            <th className="px-3 py-2 font-medium">{t('documents.columns.file')}</th>
            <th className="px-3 py-2 font-medium">{t('documents.columns.status')}</th>
            <th className="px-3 py-2 font-medium">{t('documents.columns.type')}</th>
            <th className="px-3 py-2 font-medium">{t('documents.columns.source')}</th>
            <th className="px-3 py-2 text-right font-medium">{t('documents.columns.size')}</th>
            <th className="px-3 py-2 font-medium">{t('documents.columns.received')}</th>
          </tr>
        </thead>
        <tbody>
          {documents.map((doc) => (
            <tr key={doc.id} className="border-t hover:bg-accent/60">
              <td className="max-w-80 truncate px-3 py-2">
                <Link
                  to="/documents/$documentId"
                  params={{ documentId: doc.id }}
                  className="hover:underline"
                  title={doc.filename}
                >
                  {doc.filename}
                </Link>
              </td>
              <td className="px-3 py-2">
                <span className="inline-flex items-center gap-2 whitespace-nowrap">
                  <StatusBadge status={doc.status} />
                  {doc.status === 'failed' && <RerunButton documentId={doc.id} />}
                </span>
              </td>
              <td className="px-3 py-2">{doc.doc_type ? docTypeLabel(t, doc.doc_type) : '—'}</td>
              <td className="px-3 py-2">{t(`documents.source.${doc.source}`)}</td>
              <td className="px-3 py-2 text-right tabular-nums">
                {formatFileSize(doc.size_bytes, i18n.language)}
              </td>
              <td className="px-3 py-2 whitespace-nowrap">
                {formatDateTime(doc.created_at, i18n.language)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
