import { useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { cn } from 'cn'
import { CircleAlert, CircleCheck, LoaderCircle } from 'lucide-react'
import { type DragEvent, useEffect, useEffectEvent, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { getGetQuotaQueryKey } from '@/api/generated/billing/billing'
import { getListDocumentsQueryKey, uploadDocument } from '@/api/generated/documents/documents'
import { ApiError } from '@/api/client'
import { usePackages, useQuota } from '@/billing/quota'
import { Button } from '@/components/ui/button'

const ACCEPT = 'application/pdf,image/png,image/jpeg,.pdf,.png,.jpg,.jpeg'

type UploadState =
  | 'uploading'
  | 'done'
  | 'duplicate'
  | 'tooLarge'
  | 'unsupported'
  | 'quotaExceeded'
  | 'dailyLimit'
  | 'failed'

interface UploadItem {
  key: number
  name: string
  state: UploadState
  // For a duplicate, the document that was uploaded before.
  documentId?: string
}

function failureState(error: unknown): UploadState {
  if (error instanceof ApiError && error.status === 413) return 'tooLarge'
  if (error instanceof ApiError && error.status === 415) return 'unsupported'
  if (error instanceof ApiError && error.status === 403) return 'quotaExceeded'
  if (error instanceof ApiError && error.status === 429) return 'dailyLimit'
  return 'failed'
}

export function UploadDropzone() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const inputRef = useRef<HTMLInputElement>(null)
  const nextKey = useRef(0)
  const [items, setItems] = useState<UploadItem[]>([])
  const [dragging, setDragging] = useState(false)
  const quota = useQuota()
  const canBuy = usePackages().enabled

  const setState = (key: number, state: UploadState, documentId?: string) => {
    setItems((current) =>
      current.map((item) => (item.key === key ? { ...item, state, documentId } : item)),
    )
  }

  const upload = async (file: File, key: number) => {
    try {
      const response = await uploadDocument({ file })
      if (response.status === 200 || response.status === 201) {
        setState(key, response.status === 200 ? 'duplicate' : 'done', response.data.id)
      } else {
        setState(key, 'failed')
      }
    } catch (error) {
      setState(key, failureState(error))
    }
  }

  const uploadAll = async (files: File[]) => {
    if (files.length === 0) return
    const added = files.map((file) => ({ file, key: nextKey.current++ }))
    setItems((current) => [
      ...added.map(({ file, key }) => ({ key, name: file.name, state: 'uploading' as const })),
      ...current,
    ])
    await Promise.all(added.map(({ file, key }) => upload(file, key)))
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: getListDocumentsQueryKey() }),
      quota && queryClient.invalidateQueries({ queryKey: getGetQuotaQueryKey() }),
    ])
  }

  // Ctrl+V anywhere on the page uploads pasted files (screenshots, copied images or files).
  const onPaste = useEffectEvent((event: ClipboardEvent) => {
    const files = Array.from(event.clipboardData?.files ?? [])
    if (files.length === 0) return
    event.preventDefault()
    void uploadAll(files)
  })
  useEffect(() => {
    document.addEventListener('paste', onPaste)
    return () => {
      document.removeEventListener('paste', onPaste)
    }
  }, [])

  const onDrop = (event: DragEvent) => {
    event.preventDefault()
    setDragging(false)
    void uploadAll(Array.from(event.dataTransfer.files))
  }

  return (
    <div className="flex flex-col gap-3">
      <div
        data-testid="dropzone"
        data-dragging={dragging || undefined}
        onDragOver={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => {
          setDragging(false)
        }}
        onDrop={onDrop}
        className={cn(
          'group flex flex-col items-center gap-3 rounded-xl border-2 border-dashed border-input bg-card p-8 text-center transition-colors',
          dragging && 'border-primary bg-accent',
        )}
      >
        <FormSet />
        <p className="text-sm text-muted-foreground">{t('upload.hint')}</p>
        <Button
          onClick={() => {
            inputRef.current?.click()
          }}
        >
          {t('upload.choose')}
        </Button>
        {quota && (
          <p className="text-xs text-muted-foreground">
            {quota.purchased > 0
              ? t('upload.quotaPurchased', { ...quota })
              : quota.remaining > 0
                ? t('upload.quota', { ...quota })
                : t('upload.quotaUsed', { limit: quota.limit })}
            {canBuy && (
              <>
                {' '}
                <Link to="/billing" className="text-primary hover:underline">
                  {t('billing.buyMore')}
                </Link>
              </>
            )}
          </p>
        )}
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPT}
          aria-label={t('upload.choose')}
          className="hidden"
          onChange={(event) => {
            const files = Array.from(event.target.files ?? [])
            event.target.value = ''
            void uploadAll(files)
          }}
        />
      </div>
      {items.length > 0 && (
        <div className="flex flex-col gap-1">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-medium">{t('upload.results')}</h2>
            <Button
              variant="ghost"
              size="xs"
              onClick={() => {
                setItems((current) => current.filter((item) => item.state === 'uploading'))
              }}
            >
              {t('upload.clear')}
            </Button>
          </div>
          <ul className="flex flex-col gap-1 text-sm">
            {items.map((item) => (
              <li key={item.key} className="flex items-center gap-2">
                <UploadStateIcon state={item.state} />
                {item.documentId ? (
                  <Link
                    to="/documents/$documentId"
                    params={{ documentId: item.documentId }}
                    className="truncate hover:underline"
                  >
                    {item.name}
                  </Link>
                ) : (
                  <span className="truncate">{item.name}</span>
                )}
                <span className="ml-auto shrink-0 text-muted-foreground">
                  {t(`upload.state.${item.state}`)}
                </span>
                {canBuy && (item.state === 'quotaExceeded' || item.state === 'dailyLimit') && (
                  <Link to="/billing" className="shrink-0 text-primary hover:underline">
                    {t('upload.buy')}
                  </Link>
                )}
                {item.state === 'duplicate' && item.documentId && (
                  <Link
                    to="/documents/$documentId"
                    params={{ documentId: item.documentId }}
                    className="shrink-0 text-primary hover:underline"
                  >
                    {t('upload.openOriginal')}
                  </Link>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

// A multi-part form: the copies fan out when a file is dragged over.
function FormSet() {
  const sheet =
    'absolute inset-0 rounded-sm border transition-transform duration-200 motion-reduce:transition-none'
  return (
    <div className="relative mb-2 h-16 w-12" aria-hidden>
      <span
        className={cn(
          sheet,
          'translate-x-2.5 rotate-12 border-chart-3/40 bg-danger group-hover:translate-x-4 group-hover:rotate-[18deg] group-data-dragging:translate-x-6 group-data-dragging:rotate-[24deg] dark:bg-chart-3',
        )}
      />
      <span
        className={cn(
          sheet,
          '-translate-x-2.5 -rotate-12 border-chart-4/50 bg-attention group-hover:-translate-x-4 group-hover:-rotate-[18deg] group-data-dragging:-translate-x-6 group-data-dragging:-rotate-[24deg] dark:bg-chart-4',
        )}
      />
      <span
        className={cn(
          sheet,
          'flex flex-col gap-1.5 border-input bg-card p-2 group-data-dragging:-translate-y-1',
        )}
      >
        <span className="h-1 w-1/2 rounded-full bg-primary" />
        <span className="h-0.5 rounded-full bg-input" />
        <span className="h-0.5 rounded-full bg-input" />
        <span className="h-0.5 rounded-full bg-input" />
        <span className="mt-auto h-1 w-2/3 self-end rounded-full bg-primary" />
      </span>
    </div>
  )
}

function UploadStateIcon({ state }: { state: UploadState }) {
  if (state === 'uploading') return <LoaderCircle className="size-4 animate-spin" aria-hidden />
  if (state === 'done' || state === 'duplicate')
    return <CircleCheck className="size-4 text-chart-1" aria-hidden />
  return <CircleAlert className="size-4 text-destructive" aria-hidden />
}
