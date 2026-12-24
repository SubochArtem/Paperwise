import { Link } from '@tanstack/react-router'
import { ArrowLeft } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError } from '@/api/client'
import { useGetContract } from '@/api/generated/contracts/contracts'
import type { ContractDetail } from '@/api/generated/model'
import { useGetDocumentReview } from '@/api/generated/review/review'
import { Button } from '@/components/ui/button'
import { ContractEditor } from '@/contracts/contract-editor'
import { toContractForm } from '@/contracts/contract-form'
import { ContractIssues } from '@/contracts/contract-issues'
import { ContractStateBadge } from '@/contracts/state-badge'
import { DocumentPreview } from '@/review/document-preview'
import { Section } from '@/review/invoice-editor'

export function ContractPage({ documentId }: { documentId: string }) {
  const { t } = useTranslation()
  const { data, isPending, error } = useGetContract(documentId)
  const contract = data?.status === 200 ? data.data : undefined

  return (
    <section className="flex flex-col gap-6">
      <Link
        to="/contracts"
        className="inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="size-4" aria-hidden />
        {t('contracts.back')}
      </Link>
      {isPending ? (
        <p className="text-sm text-muted-foreground">{t('contracts.loading')}</p>
      ) : !contract ? (
        <p className="text-sm text-destructive">
          {error instanceof ApiError && error.status === 404
            ? t('contracts.notFound')
            : t('contracts.loadError')}
        </p>
      ) : (
        <ContractView contract={contract} />
      )}
    </section>
  )
}

function ContractView({ contract }: { contract: ContractDetail }) {
  const { t } = useTranslation()
  const shown = contract.approved ?? contract.extracted
  const [form] = useState(() => toContractForm(shown))
  const [original] = useState(() => toContractForm(contract.approved ?? contract.extracted))
  const issues = contract.analysis?.issues ?? []

  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <div className="flex min-w-0 flex-col gap-6">
        <header className="flex flex-col gap-3">
          <p className="text-sm text-muted-foreground">{t('contracts.title')}</p>
          <h1 className="text-3xl font-bold">
            {shown?.number
              ? t('contracts.numbered', { number: shown.number })
              : (contract.filename ?? t('contracts.title'))}
          </h1>
          {shown?.subject && <p className="text-muted-foreground">{shown.subject}</p>}
          <div className="flex flex-wrap items-center gap-2">
            {contract.state ? (
              <ContractStateBadge state={contract.state} />
            ) : (
              <span className="text-sm text-muted-foreground">{t('contracts.notApproved')}</span>
            )}
            <ReviewLink documentId={contract.document_id} />
            <Button asChild variant="outline" size="sm">
              <Link to="/documents/$documentId" params={{ documentId: contract.document_id }}>
                {t('contracts.openDocument')}
              </Link>
            </Button>
          </div>
        </header>
        <Section title={t('contracts.sections.issues')}>
          <ContractIssues issues={issues} />
        </Section>
        <ContractEditor form={form} original={original} issues={issues} serverErrors={[]} />
      </div>
      <div className="xl:sticky xl:top-8 xl:h-[calc(100svh-4rem)]">
        <DocumentPreview
          documentId={contract.document_id}
          mimeType={contract.mime_type}
          filename={contract.filename}
        />
      </div>
    </div>
  )
}

function ReviewLink({ documentId }: { documentId: string }) {
  const { t } = useTranslation()
  const { data } = useGetDocumentReview(documentId, { query: { retry: false } })
  const review = data?.status === 200 ? data.data : undefined
  if (review?.status !== 'pending') return null
  return (
    <Button asChild size="sm">
      <Link to="/review/$reviewId" params={{ reviewId: review.id }}>
        {t('document.openReview')}
      </Link>
    </Button>
  )
}
