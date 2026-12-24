import { useQueryClient } from '@tanstack/react-query'
import { Send } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { TelegramLinkCodeResponse } from '@/api/generated/model'
import {
  getGetTelegramStatusQueryKey,
  useCreateTelegramLinkCode,
  useGetTelegramStatus,
  useUnlinkTelegram,
} from '@/api/generated/notifications/notifications'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { formatDateTime } from '@/documents/format'
import { TelegramPreferences } from '@/notifications/telegram-preferences'

const LINK_POLL_MS = 3000

export function TelegramSettings() {
  const { t, i18n } = useTranslation()
  const queryClient = useQueryClient()
  const [pending, setPending] = useState<TelegramLinkCodeResponse | null>(null)
  const { data, isPending, isError } = useGetTelegramStatus({
    query: {
      // Polls only while a link is waiting to be opened in Telegram.
      refetchInterval: (query) => {
        const status = query.state.data?.status === 200 ? query.state.data.data : undefined
        return pending && !status?.link ? LINK_POLL_MS : false
      },
    },
  })
  const status = data?.status === 200 ? data.data : undefined
  const invalidate = () =>
    queryClient.invalidateQueries({ queryKey: getGetTelegramStatusQueryKey() })
  const createCode = useCreateTelegramLinkCode({
    mutation: {
      onSuccess: (response) => {
        if (response.status === 201) setPending(response.data)
      },
    },
  })
  const unlink = useUnlinkTelegram({
    mutation: {
      onSuccess: async () => {
        setPending(null)
        await invalidate()
      },
    },
  })
  const waiting = pending !== null && !status?.link

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="text-lg font-semibold">{t('telegram.title')}</h2>
        <p className="text-sm text-muted-foreground">{t('telegram.description')}</p>
      </div>
      {isPending ? (
        <p className="text-sm text-muted-foreground">{t('telegram.loading')}</p>
      ) : isError || !status ? (
        <p className="text-sm text-destructive">{t('telegram.loadError')}</p>
      ) : !status.enabled ? (
        <p className="text-sm text-muted-foreground">{t('telegram.notConfigured')}</p>
      ) : (
        <div className="flex flex-col gap-3 rounded-xl border bg-card p-4">
          {status.link ? (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-col gap-1">
                <div className="flex items-center gap-2">
                  <Badge variant="success">{t('telegram.connected')}</Badge>
                  {status.link.username && (
                    <span className="font-medium">@{status.link.username}</span>
                  )}
                </div>
                <span className="text-sm text-muted-foreground">
                  {t('telegram.since', {
                    date: formatDateTime(status.link.linked_at, i18n.language),
                  })}
                </span>
              </div>
              <Button
                size="sm"
                variant="outline"
                disabled={unlink.isPending}
                onClick={() => {
                  if (window.confirm(t('telegram.confirmDisconnect'))) unlink.mutate()
                }}
              >
                {unlink.isPending ? t('telegram.disconnecting') : t('telegram.disconnect')}
              </Button>
              <div className="basis-full">
                <TelegramPreferences muted={status.link.muted} />
              </div>
            </div>
          ) : waiting ? (
            <div className="flex flex-col gap-3">
              <p className="text-sm">
                {t('telegram.openLink', {
                  bot: status.bot_username,
                  time: formatDateTime(pending.expires_at, i18n.language),
                })}
              </p>
              <div className="flex flex-wrap items-center gap-3">
                <Button asChild>
                  <a href={pending.url} target="_blank" rel="noreferrer">
                    <Send aria-hidden />
                    {t('telegram.openTelegram')}
                  </a>
                </Button>
                <span className="text-sm text-muted-foreground" role="status">
                  {t('telegram.waiting')}
                </span>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="text-sm text-muted-foreground">
                {t('telegram.notConnected', { bot: status.bot_username })}
              </span>
              <Button
                disabled={createCode.isPending}
                onClick={() => {
                  createCode.mutate()
                }}
              >
                <Send aria-hidden />
                {t('telegram.connect')}
              </Button>
            </div>
          )}
          {(createCode.isError || unlink.isError) && (
            <p role="alert" className="text-sm text-destructive">
              {t('telegram.failed')}
            </p>
          )}
        </div>
      )}
    </div>
  )
}
