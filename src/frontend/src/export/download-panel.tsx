import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  downloadApprovedInvoices,
  downloadKinds,
  downloadParams,
  type DownloadKind,
} from '@/export/download'

type Problem = 'range' | 'tooMany' | 'failed'

export function DownloadPanel() {
  const { t } = useTranslation()
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [pending, setPending] = useState<DownloadKind>()
  const [problem, setProblem] = useState<Problem>()

  async function download(kind: DownloadKind) {
    if (from && to && from > to) {
      setProblem('range')
      return
    }
    setProblem(undefined)
    setPending(kind)
    try {
      await downloadApprovedInvoices(downloadParams(kind, from, to))
    } catch (error) {
      setProblem(error instanceof ApiError && error.status === 422 ? 'tooMany' : 'failed')
    } finally {
      setPending(undefined)
    }
  }

  return (
    <section
      aria-labelledby="download-heading"
      className="flex flex-col gap-3 rounded-xl border bg-card p-4"
    >
      <div className="flex flex-col gap-1">
        <h2 id="download-heading" className="font-medium">
          {t('export.download.title')}
        </h2>
        <p className="text-sm text-muted-foreground">{t('export.download.hint')}</p>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="download-from">{t('export.download.from')}</Label>
          <Input
            id="download-from"
            type="date"
            className="w-40"
            value={from}
            onChange={(event) => {
              setFrom(event.target.value)
            }}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="download-to">{t('export.download.to')}</Label>
          <Input
            id="download-to"
            type="date"
            className="w-40"
            value={to}
            onChange={(event) => {
              setTo(event.target.value)
            }}
          />
        </div>
        {downloadKinds.map((kind) => (
          <Button
            key={kind}
            variant={kind === 'xlsx' ? 'default' : 'outline'}
            disabled={pending !== undefined}
            onClick={() => {
              void download(kind)
            }}
          >
            {pending === kind ? t('export.download.preparing') : t(`export.download.kinds.${kind}`)}
          </Button>
        ))}
      </div>
      {problem && (
        <p role="alert" className="text-sm text-destructive">
          {t(`export.download.problems.${problem}`)}
        </p>
      )}
    </section>
  )
}
