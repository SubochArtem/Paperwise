import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { NotificationKind } from '@/api/generated/model'
import {
  getGetTelegramStatusQueryKey,
  useUpdateTelegramPreferences,
} from '@/api/generated/notifications/notifications'

const kinds = Object.values(NotificationKind)

export function TelegramPreferences({ muted }: { muted: NotificationKind[] }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const update = useUpdateTelegramPreferences({
    mutation: {
      onSettled: () => queryClient.invalidateQueries({ queryKey: getGetTelegramStatusQueryKey() }),
    },
  })
  const current = update.isPending ? update.variables.data.muted : muted

  return (
    <fieldset className="flex flex-col gap-2 border-t pt-3">
      <legend className="float-left mb-1 text-sm font-medium">
        {t('telegram.preferences.title')}
      </legend>
      {kinds.map((kind) => (
        <label key={kind} className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-0.5 size-4 accent-primary"
            checked={!current.includes(kind)}
            disabled={update.isPending}
            onChange={(event) => {
              const next = event.target.checked
                ? current.filter((k) => k !== kind)
                : [...current, kind]
              update.mutate({ data: { muted: next } })
            }}
          />
          <span className="flex flex-col">
            <span>{t(`telegram.preferences.kinds.${kind}.label`)}</span>
            <span className="text-muted-foreground">
              {t(`telegram.preferences.kinds.${kind}.hint`)}
            </span>
          </span>
        </label>
      ))}
      {update.isError && (
        <p role="alert" className="text-sm text-destructive">
          {t('telegram.failed')}
        </p>
      )}
    </fieldset>
  )
}
