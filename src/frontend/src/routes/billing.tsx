import { createFileRoute } from '@tanstack/react-router'
import { BillingPage } from '@/billing/billing-page'

interface BillingSearch {
  page?: number
}

function validateSearch(search: Record<string, unknown>): BillingSearch {
  const page = Number(search.page)
  return { page: Number.isInteger(page) && page > 1 ? page : undefined }
}

export const Route = createFileRoute('/billing')({
  validateSearch,
  component: BillingRoute,
})

function BillingRoute() {
  const { page = 1 } = Route.useSearch()
  const navigate = Route.useNavigate()
  return (
    <BillingPage
      page={page}
      onPage={(next) => {
        void navigate({ search: { page: next > 1 ? next : undefined } })
      }}
    />
  )
}
