import { keepPreviousData } from '@tanstack/react-query'
import { createFileRoute } from '@tanstack/react-router'
import { useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { useListDocuments } from '@/api/generated/documents/documents'
import { Button } from '@/components/ui/button'
import { DocumentFilters } from '@/documents/document-filters'
import { DocumentsTable } from '@/documents/documents-table'
import { type DocumentsSearch, hasFilters, toListParams, validateSearch } from '@/documents/filters'

const PAGE_SIZE = 25

export const Route = createFileRoute('/documents/')({
  validateSearch,
  component: DocumentsPage,
})

function DocumentsPage() {
  const { t } = useTranslation()
  const search = Route.useSearch()
  const { page = 1 } = search
  const navigate = Route.useNavigate()
  const offset = (page - 1) * PAGE_SIZE
  const { data, isPending, isError } = useListDocuments(toListParams(search, PAGE_SIZE, offset), {
    query: { placeholderData: keepPreviousData },
  })
  const list = data?.status === 200 ? data.data : undefined
  const total = list?.total ?? 0

  const setSearch = useCallback(
    (next: DocumentsSearch) => {
      void navigate({ search: next, replace: true })
    },
    [navigate],
  )

  const goToPage = (next: number) => {
    void navigate({ search: (prev) => ({ ...prev, page: next > 1 ? next : undefined }) })
  }

  return (
    <section className="flex max-w-5xl flex-col gap-6">
      <header className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold">{t('nav.documents')}</h1>
        <p className="text-muted-foreground">{t('pages.documents')}</p>
      </header>
      <DocumentFilters search={search} onChange={setSearch} />
      {isPending ? (
        <p className="text-sm text-muted-foreground">{t('documents.loading')}</p>
      ) : isError ? (
        <p className="text-sm text-destructive">{t('documents.loadError')}</p>
      ) : !list || list.items.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          {hasFilters(search) ? t('documents.noMatches') : t('documents.empty')}
        </p>
      ) : (
        <>
          <DocumentsTable documents={list.items} />
          <nav className="flex items-center justify-end gap-3 text-sm">
            <span className="text-muted-foreground">
              {t('documents.pagination.range', {
                from: offset + 1,
                to: offset + list.items.length,
                total,
              })}
            </span>
            <Button
              size="sm"
              variant="outline"
              disabled={page <= 1}
              onClick={() => {
                goToPage(page - 1)
              }}
            >
              {t('documents.pagination.previous')}
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={offset + list.items.length >= total}
              onClick={() => {
                goToPage(page + 1)
              }}
            >
              {t('documents.pagination.next')}
            </Button>
          </nav>
        </>
      )}
    </section>
  )
}
