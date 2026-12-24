import { CircleAlert, TriangleAlert } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import type { ContractIssueOut } from '@/api/generated/model'
import { contractFieldId } from '@/contracts/contract-form'
import { contractIssueText } from '@/contracts/labels'

export function ContractIssues({ issues }: { issues: ContractIssueOut[] }) {
  const { t } = useTranslation()
  if (issues.length === 0) {
    return <p className="text-sm text-muted-foreground">{t('contracts.noIssues')}</p>
  }
  const sorted = [...issues].sort(
    (a, b) => Number(a.severity === 'warning') - Number(b.severity === 'warning'),
  )
  return (
    <ul className="flex flex-col gap-1.5">
      {sorted.map((issue, i) => {
        const Icon = issue.severity === 'error' ? CircleAlert : TriangleAlert
        const against = issue.params.against
        return (
          <li key={`${issue.rule}-${String(i)}`}>
            <button
              type="button"
              onClick={() => {
                if (issue.field_path) {
                  document.getElementById(contractFieldId(issue.field_path))?.focus()
                }
              }}
              className="flex w-full items-start gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted"
            >
              <Icon
                className={
                  issue.severity === 'error'
                    ? 'mt-0.5 size-4 shrink-0 text-destructive'
                    : 'mt-0.5 size-4 shrink-0 text-warning'
                }
                aria-label={t(`review.severity.${issue.severity}`)}
              />
              <span className="flex flex-col gap-1">
                <span>
                  {contractIssueText(t, issue)}
                  {(against === 'supplier' || against === 'customer') && (
                    <span className="text-muted-foreground">
                      {' '}
                      ({t(`contracts.against.${against}`)})
                    </span>
                  )}
                </span>
                {issue.params.quote && (
                  <q className="border-l-2 pl-2 text-muted-foreground italic">
                    {issue.params.quote}
                  </q>
                )}
              </span>
            </button>
          </li>
        )
      })}
    </ul>
  )
}
