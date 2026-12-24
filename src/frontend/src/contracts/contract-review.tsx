import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useGetContract } from '@/api/generated/contracts/contracts'
import type { ReviewDetail } from '@/api/generated/model'
import { ContractEditor } from '@/contracts/contract-editor'
import {
  contractPathFromLoc,
  toContractForm,
  toContractInput,
  type ContractForm,
} from '@/contracts/contract-form'
import { ContractIssues } from '@/contracts/contract-issues'
import { contractFieldLabel } from '@/contracts/labels'
import { DocumentPreview } from '@/review/document-preview'
import { Section } from '@/review/invoice-editor'
import { useReviewActions } from '@/review/review-actions'
import { BackLink, CompletedBanner, ReviewActions } from '@/review/review-shared'

export function ContractReviewWorkspace({ detail }: { detail: ReviewDetail }) {
  const { t } = useTranslation()
  const pending = detail.status === 'pending'
  const [original] = useState(() => toContractForm(detail.extracted_contract))
  const [form, setForm] = useState<ContractForm>(() =>
    toContractForm(detail.approved_contract ?? detail.extracted_contract),
  )
  const contract = useGetContract(detail.document_id)
  const analysis = contract.data?.status === 200 ? contract.data.data.analysis : undefined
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
          <p className="text-sm text-muted-foreground">{t('contracts.title')}</p>
          <h1 className="text-3xl font-bold">
            {detail.supplier_name ?? detail.filename ?? t('nav.review')}
          </h1>
          {detail.invoice_number && (
            <p className="text-muted-foreground">
              {t('contracts.fields.number')}: {detail.invoice_number}
            </p>
          )}
        </header>

        {!pending && <CompletedBanner detail={detail} />}

        <Section title={t('contracts.sections.issues')}>
          {contract.isPending ? (
            <p className="text-sm text-muted-foreground">{t('review.loading')}</p>
          ) : !analysis ? (
            <p className="text-sm text-destructive">{t('review.issuesLoadError')}</p>
          ) : (
            <ContractIssues issues={analysis.issues} />
          )}
        </Section>

        <ContractEditor
          form={form}
          original={original}
          issues={analysis?.issues ?? []}
          serverErrors={actions.invalidLocs.flatMap((loc) => contractPathFromLoc(loc) ?? [])}
          onChange={pending ? setForm : undefined}
        />

        {pending && (
          <ReviewActions
            actions={actions}
            onApprove={() => {
              actions.approve({ contract: toContractInput(form) })
            }}
          />
        )}
        {!pending && detail.corrections.length > 0 && (
          <Section title={t('review.sections.corrections')}>
            <ul className="flex flex-col gap-1 text-sm">
              {detail.corrections.map((c) => (
                <li key={c.field_path}>
                  <span className="font-medium">{contractFieldLabel(t, c.field_path)}: </span>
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
