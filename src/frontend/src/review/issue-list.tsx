import { CircleAlert, TriangleAlert } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import type { IssueOut } from '@/api/generated/model'
import { fieldId, fieldPathOf } from '@/review/invoice-form'
import { fieldLabel, issueText } from '@/review/labels'

function focusField(path: string | null) {
  if (!path) return
  document.getElementById(fieldId(fieldPathOf(path)))?.focus()
}

export function IssueList({ issues }: { issues: IssueOut[] }) {
  const { t } = useTranslation()
  const sorted = [...issues].sort(
    (a, b) => Number(a.severity === 'warning') - Number(b.severity === 'warning'),
  )
  return (
    <ul className="flex flex-col gap-1.5">
      {sorted.map((issue, i) => {
        const Icon = issue.severity === 'error' ? CircleAlert : TriangleAlert
        return (
          <li key={`${issue.rule}-${String(i)}`}>
            <button
              type="button"
              disabled={!issue.field_path}
              onClick={() => {
                focusField(issue.field_path)
              }}
              className="flex w-full items-start gap-2 rounded-md px-2 py-1.5 text-left text-sm enabled:hover:bg-accent"
            >
              <Icon
                className={
                  issue.severity === 'error'
                    ? 'mt-0.5 size-4 shrink-0 text-destructive'
                    : 'mt-0.5 size-4 shrink-0 text-warning'
                }
                aria-label={t(`review.severity.${issue.severity}`)}
              />
              <span>
                {issue.field_path && (
                  <span className="font-medium">{fieldLabel(t, issue.field_path)}: </span>
                )}
                {issueText(t, issue)}
              </span>
            </button>
          </li>
        )
      })}
    </ul>
  )
}
