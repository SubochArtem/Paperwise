import { useTranslation } from 'react-i18next'
import { useHealth } from '@/api/generated/health/health'
import { Badge } from '@/components/ui/badge'

export function ApiStatus() {
  const { t } = useTranslation()
  const { isPending, isError } = useHealth({ query: { refetchInterval: 30_000 } })

  if (isPending) return <Badge variant="outline">{t('apiStatus.checking')}</Badge>
  if (isError) return <Badge variant="danger">{t('apiStatus.offline')}</Badge>
  return <Badge variant="success">{t('apiStatus.online')}</Badge>
}
