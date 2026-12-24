import { useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import {
  getGetExtractionSettingsQueryKey,
  useGetExtractionSettings,
  useUpdateExtractionSettings,
} from '@/api/generated/extraction/extraction'

export function ExtractionSettings() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const { data, isPending, isError } = useGetExtractionSettings()
  const settings = data?.status === 200 ? data.data : undefined
  const update = useUpdateExtractionSettings({
    mutation: {
      onSuccess: () =>
        queryClient.invalidateQueries({ queryKey: getGetExtractionSettingsQueryKey() }),
    },
  })

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="text-lg font-semibold">{t('extractionSettings.title')}</h2>
        <p className="text-sm text-muted-foreground">{t('extractionSettings.description')}</p>
      </div>
      {isPending ? (
        <p className="text-sm text-muted-foreground">{t('extractionSettings.loading')}</p>
      ) : isError || !settings ? (
        <p className="text-sm text-destructive">{t('extractionSettings.loadError')}</p>
      ) : (
        <label
          htmlFor="supplier-memory"
          className="flex items-start gap-3 rounded-xl border bg-card p-4 text-sm"
        >
          <input
            id="supplier-memory"
            type="checkbox"
            className="mt-0.5 size-4 accent-primary"
            checked={settings.supplier_memory}
            disabled={update.isPending}
            onChange={(event) => {
              update.mutate({ data: { supplier_memory: event.target.checked } })
            }}
          />
          <span className="flex flex-col gap-1">
            <span className="font-medium">{t('extractionSettings.supplierMemory')}</span>
            <span className="text-muted-foreground">
              {t('extractionSettings.supplierMemoryHint')}
            </span>
            {update.isError && (
              <span className="text-destructive">{t('extractionSettings.saveError')}</span>
            )}
          </span>
        </label>
      )}
    </div>
  )
}
