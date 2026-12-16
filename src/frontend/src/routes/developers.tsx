import { createFileRoute } from '@tanstack/react-router'
import { ApiDocsPage } from '@/api-docs/api-docs-page'

export const Route = createFileRoute('/developers')({
  component: ApiDocsPage,
})
