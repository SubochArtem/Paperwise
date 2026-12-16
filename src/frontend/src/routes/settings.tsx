import { createFileRoute } from '@tanstack/react-router'
import { useTranslation } from 'react-i18next'
import { ApiKeySettings } from '@/auth/api-key-settings'
import { useCurrentUser } from '@/auth/session'
import { ExtractionSettings } from '@/extraction/extraction-settings'
import { ExportTargets } from '@/export/export-targets'
import { MailboxSettings } from '@/mailboxes/mailbox-settings'
import { TelegramSettings } from '@/notifications/telegram-settings'

export const Route = createFileRoute('/settings')({
  component: SettingsPage,
})

function SettingsPage() {
  const { t } = useTranslation()
  // Demo users manage only their own connections; the rest is administration.
  const isDemo = useCurrentUser()?.role === 'demo'
  return (
    <section className="flex max-w-4xl flex-col gap-8">
      <header className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold">{t('nav.settings')}</h1>
        <p className="text-muted-foreground">{t('pages.settings')}</p>
      </header>
      {isDemo ? null : <ExtractionSettings />}
      <TelegramSettings />
      <MailboxSettings />
      <ExportTargets />
      <ApiKeySettings />
    </section>
  )
}
