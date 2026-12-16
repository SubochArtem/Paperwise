import { Link } from '@tanstack/react-router'
import { useTranslation } from 'react-i18next'
import type { Translation } from '@/i18n/locales/en'

type EndpointKey = keyof Translation['apiDocs']['endpoints']
type GroupKey = keyof Translation['apiDocs']['groups']
type ErrorKey = keyof Translation['apiDocs']['errors']

interface Endpoint {
  key: EndpointKey
  method: 'GET' | 'POST'
  path: string
}

const groups: readonly { key: GroupKey; endpoints: readonly Endpoint[] }[] = [
  {
    key: 'account',
    endpoints: [
      { key: 'quota', method: 'GET', path: '/api/quota' },
      { key: 'me', method: 'GET', path: '/api/auth/me' },
    ],
  },
  {
    key: 'documents',
    endpoints: [
      { key: 'upload', method: 'POST', path: '/api/documents' },
      { key: 'list', method: 'GET', path: '/api/documents' },
      { key: 'get', method: 'GET', path: '/api/documents/{id}' },
      { key: 'file', method: 'GET', path: '/api/documents/{id}/file' },
    ],
  },
  {
    key: 'results',
    endpoints: [
      { key: 'extraction', method: 'GET', path: '/api/documents/{id}/extraction' },
      { key: 'issues', method: 'GET', path: '/api/documents/{id}/issues' },
      { key: 'rerun', method: 'POST', path: '/api/documents/{id}/extraction/rerun' },
    ],
  },
  {
    key: 'review',
    endpoints: [
      { key: 'review', method: 'GET', path: '/api/documents/{id}/review' },
      { key: 'approve', method: 'POST', path: '/api/reviews/{review_id}/approve' },
      { key: 'reject', method: 'POST', path: '/api/reviews/{review_id}/reject' },
    ],
  },
]

const errors: readonly { code: number; key: ErrorKey }[] = [
  { code: 401, key: 'unauthorized' },
  { code: 403, key: 'forbidden' },
  { code: 404, key: 'notFound' },
  { code: 409, key: 'conflict' },
  { code: 413, key: 'tooLarge' },
  { code: 415, key: 'unsupported' },
  { code: 422, key: 'invalid' },
  { code: 429, key: 'dailyLimit' },
]

const statuses = [
  'received',
  'extracting',
  'validating',
  'needs_review',
  'approved',
  'rejected',
  'exported',
  'failed',
] as const

function Code({ children }: { children: string }) {
  return (
    <pre className="overflow-x-auto rounded-lg border bg-muted p-3 font-mono text-xs leading-relaxed">
      {children}
    </pre>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-lg font-semibold">{title}</h2>
      {children}
    </section>
  )
}

export function ApiDocsPage() {
  const { t } = useTranslation()
  const base = window.location.origin
  const auth = '-H "Authorization: Bearer $PAPERWISE_KEY"'

  return (
    <article className="flex max-w-4xl flex-col gap-8">
      <header className="flex flex-col gap-2">
        <h1 className="text-2xl font-semibold">{t('apiDocs.title')}</h1>
        <p className="text-muted-foreground">{t('apiDocs.intro')}</p>
        <p className="text-sm">
          <a className="underline" href="/api/docs" target="_blank" rel="noreferrer">
            {t('apiDocs.swagger')}
          </a>
        </p>
      </header>

      <Section title={t('apiDocs.auth.title')}>
        <p className="text-sm">
          {t('apiDocs.auth.text')}{' '}
          <Link className="underline" to="/settings">
            {t('apiDocs.auth.settings')}
          </Link>
        </p>
        <Code>{`export PAPERWISE_KEY=pw_...\ncurl ${auth} ${base}/api/quota`}</Code>
        <p className="text-sm text-muted-foreground">{t('apiDocs.auth.quota')}</p>
        <p className="text-sm text-muted-foreground">{t('apiDocs.auth.browserOnly')}</p>
      </Section>

      <Section title={t('apiDocs.quickstart.title')}>
        <ol className="flex list-decimal flex-col gap-3 pl-5 text-sm marker:text-muted-foreground">
          <li className="space-y-2 pl-1">
            {t('apiDocs.quickstart.upload')}
            <Code>{`curl ${auth} -F file=@invoice.pdf ${base}/api/documents`}</Code>
          </li>
          <li className="space-y-2 pl-1">
            {t('apiDocs.quickstart.status')}
            <Code>{`curl ${auth} ${base}/api/documents/$DOCUMENT_ID`}</Code>
          </li>
          <li className="space-y-2 pl-1">
            {t('apiDocs.quickstart.data')}
            <Code>{`curl ${auth} ${base}/api/documents/$DOCUMENT_ID/extraction\ncurl ${auth} ${base}/api/documents/$DOCUMENT_ID/issues`}</Code>
          </li>
          <li className="space-y-2 pl-1">
            {t('apiDocs.quickstart.review')}
            <Code>{`curl ${auth} ${base}/api/documents/$DOCUMENT_ID/review\ncurl ${auth} -X POST ${base}/api/reviews/$REVIEW_ID/reject \\\n  -H "Content-Type: application/json" -d '{"reason": "Duplicate"}'`}</Code>
          </li>
          <li className="space-y-2 pl-1">
            {t('apiDocs.quickstart.poll')}
            <Code>{`curl ${auth} -G ${base}/api/documents \\\n  -d source=api -d status=needs_review -d updated_since=2026-12-01T00:00:00Z`}</Code>
          </li>
        </ol>
      </Section>

      <Section title={t('apiDocs.endpointsTitle')}>
        {groups.map((group) => (
          <div key={group.key} className="flex flex-col gap-2">
            <h3 className="font-medium">{t(`apiDocs.groups.${group.key}`)}</h3>
            <div className="overflow-hidden rounded-lg border">
              <table className="w-full table-fixed text-sm">
                <tbody className="divide-y">
                  {group.endpoints.map((endpoint) => (
                    <tr key={endpoint.key} className="align-top">
                      <td className="w-16 p-3">
                        <span
                          className={
                            endpoint.method === 'GET'
                              ? 'font-mono text-xs font-semibold text-sky-700 dark:text-sky-400'
                              : 'font-mono text-xs font-semibold text-emerald-700 dark:text-emerald-400'
                          }
                        >
                          {endpoint.method}
                        </span>
                      </td>
                      <td className="w-80 p-3 font-mono text-xs whitespace-nowrap">
                        {endpoint.path}
                      </td>
                      <td className="p-3 text-muted-foreground">
                        {t(`apiDocs.endpoints.${endpoint.key}`)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ))}
      </Section>

      <Section title={t('apiDocs.statusesTitle')}>
        <p className="text-sm">{t('apiDocs.statusesText')}</p>
        <p className="flex flex-wrap gap-2">
          {statuses.map((status) => (
            <span key={status} className="rounded border px-2 py-0.5 text-xs">
              <code className="font-mono">{status}</code>{' '}
              <span className="text-muted-foreground">{t(`documents.status.${status}`)}</span>
            </span>
          ))}
        </p>
      </Section>

      <Section title={t('apiDocs.errorsTitle')}>
        <p className="text-sm">{t('apiDocs.errorsText')}</p>
        <div className="overflow-hidden rounded-lg border">
          <table className="w-full text-sm">
            <tbody className="divide-y">
              {errors.map((error) => (
                <tr key={error.code}>
                  <td className="w-16 p-3 font-mono text-xs font-semibold">{error.code}</td>
                  <td className="p-3 text-muted-foreground">{t(`apiDocs.errors.${error.key}`)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
    </article>
  )
}
