import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError } from '@/api/client'
import type { ReviewDetail } from '@/api/generated/model'
import { useGetReview } from '@/api/generated/review/review'
import { useGetIssues } from '@/api/generated/validation/validation'
import { ContractReviewWorkspace } from '@/contracts/contract-review'
import { CounterpartyPicker } from '@/review/counterparty-picker'
import { DocumentPreview } from '@/review/document-preview'
import { InvoiceEditor, Section } from '@/review/invoice-editor'
import { pathFromLoc, toForm, toInput, type InvoiceForm } from '@/review/invoice-form'
import { IssueList } from '@/review/issue-list'
import { fieldLabel } from '@/review/labels'
import { useReviewActions } from '@/review/review-actions'
import { BackLink, CompletedBanner, ReviewActions } from '@/review/review-shared'

export function ReviewPage({ reviewId }: { reviewId: string }) {
  const { t } = useTranslation()
  const { data, isPending, error } = useGetReview(reviewId)

  if (isPending) return <p className="text-sm text-muted-foreground">{t('review.loading')}</p>
  if (error instanceof ApiError && error.status === 404) {
    return <Message text={t('review.notFound')} />
  }
  if (data?.status !== 200) return <Message text={t('review.loadError')} error />
  const detail = data.data
  const key = `${detail.id}:${detail.status}`
  return detail.doc_type === 'contract' ? (
    <ContractReviewWorkspace key={key} detail={detail} />
  ) : (
    <ReviewWorkspace key={key} detail={detail} />
  )
}

function Message({ text, error = false }: { text: string; error?: boolean }) {
  return (
    <div className="flex flex-col items-start gap-3">
      <BackLink />
      <p className={error ? 'text-sm text-destructive' : 'text-sm text-muted-foreground'}>{text}</p>
    </div>
  )
}

function ReviewWorkspace({ detail }: { detail: ReviewDetail }) {
  const { t } = useTranslation()
  const pending = detail.status === 'pending'
  const [original] = useState(() => toForm(detail.extracted))
  const [form, setForm] = useState<InvoiceForm>(() => toForm(detail.approved ?? detail.extracted))
  const [counterpartyId, setCounterpartyId] = useState(detail.counterparty_id)
  const issues = useGetIssues(detail.document_id)
  const report = issues.data?.status === 200 ? issues.data.data : undefined
  const actions = useReviewActions(detail)

  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <div className="xl:sticky xl:top-8 xl:h-[calc(100svh-4rem)]">
        <DocumentPreview
          documentId={detail.document_id}
          mimeType={detail.mime_type}
          filename={detail.filename}
        />
      </div>

      <div className="flex min-w-0 flex-col gap-6">
        <header className="flex flex-col gap-2">
          <BackLink />
          <h1 className="text-3xl font-bold">
            {detail.supplier_name ?? detail.filename ?? t('nav.review')}
          </h1>
          {detail.invoice_number && (
            <p className="text-muted-foreground">
              {t('review.fields.number')}: {detail.invoice_number}
            </p>
          )}
        </header>

        {!pending && <CompletedBanner detail={detail} />}

        <Section title={t('review.sections.issues')}>
          {issues.isPending ? (
            <p className="text-sm text-muted-foreground">{t('review.loading')}</p>
          ) : !report ? (
            <p className="text-sm text-destructive">{t('review.issuesLoadError')}</p>
          ) : report.issues.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t('review.noIssues')}</p>
          ) : (
            <IssueList issues={report.issues} />
          )}
        </Section>

        <Section title={t('review.sections.counterparty')}>
          <CounterpartyPicker
            value={counterpartyId}
            onChange={pending ? setCounterpartyId : undefined}
          />
        </Section>

        <InvoiceEditor
          form={form}
          original={original}
          issues={report?.issues ?? []}
          serverErrors={actions.invalidLocs.flatMap((loc) => pathFromLoc(loc) ?? [])}
          onChange={pending ? setForm : undefined}
        />

        {pending && (
          <ReviewActions
            actions={actions}
            onApprove={() => {
              actions.approve({
                invoice: toInput(form),
                ...(counterpartyId === detail.counterparty_id
                  ? {}
                  : { counterparty_id: counterpartyId }),
              })
            }}
          />
        )}
        {!pending && detail.corrections.length > 0 && (
          <Section title={t('review.sections.corrections')}>
            <ul className="flex flex-col gap-1 text-sm">
              {detail.corrections.map((c) => (
                <li key={c.field_path}>
                  <span className="font-medium">{fieldLabel(t, c.field_path)}: </span>
                  <span className="text-muted-foreground line-through">
                    {c.old_value ?? '—'}
                  </span> → {c.new_value ?? '—'}
                </li>
              ))}
            </ul>
          </Section>
        )}
      </div>
    </div>
  )
}
