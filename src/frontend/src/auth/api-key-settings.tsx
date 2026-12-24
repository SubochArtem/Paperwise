import { useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Copy, KeyRound } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import {
  getListApiKeysQueryKey,
  useCreateApiKey,
  useListApiKeys,
  useRevokeApiKey,
} from '@/api/generated/identity/identity'
import { ApiError } from '@/api/client'
import type { CreatedApiKey } from '@/api/generated/model'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { formatDateTime } from '@/documents/format'

export function ApiKeySettings() {
  const { t, i18n } = useTranslation()
  const queryClient = useQueryClient()
  const { data, isPending, isError } = useListApiKeys()
  const keys = data?.status === 200 ? data.data : undefined
  const [name, setName] = useState('')
  const [created, setCreated] = useState<CreatedApiKey | null>(null)
  const [copied, setCopied] = useState(false)
  const invalidate = () => queryClient.invalidateQueries({ queryKey: getListApiKeysQueryKey() })
  const create = useCreateApiKey({
    mutation: {
      onSuccess: async (response) => {
        if (response.status !== 201) return
        setCreated(response.data)
        setCopied(false)
        setName('')
        await invalidate()
      },
    },
  })
  const revoke = useRevokeApiKey({
    mutation: {
      onSuccess: async () => {
        await invalidate()
      },
    },
  })
  const limitReached = create.error instanceof ApiError && create.error.status === 409

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="text-lg font-semibold">{t('apiKeys.title')}</h2>
        <p className="text-sm text-muted-foreground">
          {t('apiKeys.description')}{' '}
          <Link className="underline" to="/developers">
            {t('apiKeys.docs')}
          </Link>
        </p>
      </div>
      <form
        className="flex flex-wrap items-center gap-3"
        onSubmit={(event) => {
          event.preventDefault()
          if (name.trim()) create.mutate({ data: { name: name.trim() } })
        }}
      >
        <Input
          className="max-w-xs"
          aria-label={t('apiKeys.name')}
          placeholder={t('apiKeys.namePlaceholder')}
          maxLength={100}
          value={name}
          onChange={(event) => {
            setName(event.target.value)
          }}
        />
        <Button type="submit" disabled={!name.trim() || create.isPending}>
          <KeyRound aria-hidden />
          {t('apiKeys.create')}
        </Button>
      </form>
      {created && (
        <div className="flex flex-col gap-3 rounded-lg border border-primary/40 bg-primary/5 p-4">
          <p className="text-sm font-medium">{t('apiKeys.createdHint', { name: created.name })}</p>
          <div className="flex flex-wrap items-center gap-2">
            <code className="rounded bg-muted px-2 py-1 font-mono text-sm break-all">
              {created.key}
            </code>
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                void navigator.clipboard.writeText(created.key).then(() => {
                  setCopied(true)
                })
              }}
            >
              <Copy aria-hidden />
              {copied ? t('apiKeys.copied') : t('apiKeys.copy')}
            </Button>
          </div>
          <pre className="overflow-x-auto rounded bg-muted p-2 font-mono text-xs">
            {`curl -H "Authorization: Bearer ${created.key}" \\\n  -F file=@invoice.pdf ${window.location.origin}/api/documents`}
          </pre>
          <div>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setCreated(null)
              }}
            >
              {t('apiKeys.done')}
            </Button>
          </div>
        </div>
      )}
      {create.isError && (
        <p role="alert" className="text-sm text-destructive">
          {limitReached ? t('apiKeys.limitReached') : t('apiKeys.failed')}
        </p>
      )}
      {revoke.isError && (
        <p role="alert" className="text-sm text-destructive">
          {t('apiKeys.failed')}
        </p>
      )}
      {isPending ? (
        <p className="text-sm text-muted-foreground">{t('apiKeys.loading')}</p>
      ) : isError || !keys ? (
        <p className="text-sm text-destructive">{t('apiKeys.loadError')}</p>
      ) : keys.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t('apiKeys.empty')}</p>
      ) : (
        <ul className="flex flex-col divide-y rounded-xl border bg-card">
          {keys.map((key) => (
            <li key={key.id} className="flex flex-wrap items-center justify-between gap-3 p-3">
              <div className="flex flex-col gap-1">
                <div className="flex items-center gap-2">
                  <span className="font-medium">{key.name}</span>
                  <code className="font-mono text-xs text-muted-foreground">{key.hint}…</code>
                </div>
                <span className="text-sm text-muted-foreground">
                  {t('apiKeys.created', { date: formatDateTime(key.created_at, i18n.language) })}
                  {' · '}
                  {key.last_used_at
                    ? t('apiKeys.lastUsed', {
                        date: formatDateTime(key.last_used_at, i18n.language),
                      })
                    : t('apiKeys.neverUsed')}
                </span>
              </div>
              <Button
                size="sm"
                variant="outline"
                disabled={revoke.isPending}
                onClick={() => {
                  if (window.confirm(t('apiKeys.confirmRevoke', { name: key.name }))) {
                    revoke.mutate({ apiKeyId: key.id })
                  }
                }}
              >
                {t('apiKeys.revoke')}
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
