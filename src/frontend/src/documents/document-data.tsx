import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import type { DocumentDetails, ExtractionOut, IssueOut } from '@/api/generated/model'
import { useGetDocumentExtraction } from '@/api/generated/extraction/extraction'
import { useGetIssues } from '@/api/generated/validation/validation'
import { formatCost } from '@/dashboard/format'
import { formatDateTime } from '@/documents/format'
import { InvoiceEditor } from '@/review/invoice-editor'
import { toForm } from '@/review/invoice-form'
import { IssueList } from '@/review/issue-list'

// 404 means "not extracted / not validated yet", which the page shows as absence, not an error.
const optional = { query: { retry: false } } as const

function useLatest(documentId: string) {
  const extraction = useGetDocumentExtraction(documentId, optional)
  const report = useGetIssues(documentId, optional)
  const latest = extraction.data?.status === 200 ? extraction.data.data : undefined
  const run = report.data?.status === 200 ? report.data.data : undefined
  // Issues from an older extraction would point at fields that no longer hold those values.
  const validation = latest && run?.extraction_id === latest.id ? run : undefined
  return { extraction: latest, issues: validation?.issues }
}

export function DocumentIssues({ document }: { document: DocumentDetails }) {
  const { t } = useTranslation()
  const { extraction, issues } = useLatest(document.id)
  if (!extraction?.invoice || !issues) return null
  return (
    <Block title={t('document.issues')}>
      {issues.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t('review.noIssues')}</p>
      ) : (
        <IssueList issues={issues} />
      )}
    </Block>
  )
}

export function DocumentExtraction({ document }: { document: DocumentDetails }) {
  const { t } = useTranslation()
  const { extraction, issues } = useLatest(document.id)
  if (!extraction) return null
  const form = extraction.invoice ? toForm(extraction.invoice) : undefined
  const fieldIssues: IssueOut[] = issues ?? []
  return (
    <>
      <ExtractionFacts extraction={extraction} />
      {form && (
        <Block title={t('document.extracted')}>
          <InvoiceEditor form={form} original={form} issues={fieldIssues} serverErrors={[]} />
        </Block>
      )}
    </>
  )
}

function ExtractionFacts({ extraction }: { extraction: ExtractionOut }) {
  const { t, i18n } = useTranslation()
  const facts: [string, string][] = [
    [t('document.extraction.at'), formatDateTime(extraction.created_at, i18n.language)],
    [t('document.extraction.attempt'), String(extraction.attempt)],
    [t('document.extraction.prompt'), extraction.prompt_version],
  ]
  if (extraction.model) facts.push([t('document.extraction.model'), extraction.model])
  if (extraction.input_mode) {
    facts.push([
      t('document.extraction.input'),
      t(`document.extraction.inputMode.${extraction.input_mode}`, {
        defaultValue: extraction.input_mode,
      }),
    ])
  }
  if (extraction.tokens_in !== null && extraction.tokens_out !== null) {
    facts.push([
      t('document.extraction.tokens'),
      t('document.extraction.tokensValue', {
        input: extraction.tokens_in,
        output: extraction.tokens_out,
      }),
    ])
  }
  if (extraction.cost !== null) {
    facts.push([t('document.extraction.cost'), formatCost(extraction.cost, i18n.language)])
  }
  if (extraction.latency_ms !== null) {
    facts.push([
      t('document.extraction.latency'),
      t('document.extraction.seconds', {
        value: new Intl.NumberFormat(i18n.language, {
          minimumFractionDigits: 1,
          maximumFractionDigits: 1,
        }).format(extraction.latency_ms / 1000),
      }),
    ])
  }

  return (
    <Block title={t('document.extraction.title')}>
      <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-sm">
        {facts.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-muted-foreground">{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {extraction.error && <p className="text-sm text-destructive">{extraction.error}</p>}
    </Block>
  )
}

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-2">
      <h2 className="text-lg font-semibold">{title}</h2>
      {children}
    </div>
  )
}
