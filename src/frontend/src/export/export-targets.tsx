import { useQueryClient } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import {
  getListExportTargetsQueryKey,
  useCreateExportTarget,
  useDeleteExportTarget,
  useListExportTargets,
  useUpdateExportTarget,
} from '@/api/generated/export/export'
import type { ExportTargetOut } from '@/api/generated/model'
import { useCurrentUser } from '@/auth/session'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  deleteErrorOf,
  saveErrorOf,
  spreadsheetUrl,
  withEnabled,
  type TargetKind,
} from '@/export/form'
import { TargetForm } from '@/export/target-form'

export function ExportTargets() {
  const { t } = useTranslation()
  const { data, isPending, isError } = useListExportTargets()
  const targets = data?.status === 200 ? data.data : undefined
  const [creating, setCreating] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  // A demo user exports their own documents to one Google Sheet.
  const isDemo = useCurrentUser()?.role === 'demo'
  const canAdd = !isDemo || targets?.length === 0

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="text-lg font-semibold">{t('export.targets.title')}</h2>
          <p className="text-sm text-muted-foreground">
            {isDemo ? t('export.targets.demoDescription') : t('export.targets.description')}
          </p>
        </div>
        {!creating && canAdd && (
          <Button
            onClick={() => {
              setCreating(true)
            }}
          >
            <Plus aria-hidden />
            {t('export.targets.add')}
          </Button>
        )}
      </div>
      {creating && (
        <CreateTarget
          kinds={isDemo ? demoKinds : undefined}
          onDone={() => {
            setCreating(false)
          }}
        />
      )}
      {isPending ? (
        <p className="text-sm text-muted-foreground">{t('export.loading')}</p>
      ) : isError || !targets ? (
        <p className="text-sm text-destructive">{t('export.targets.loadError')}</p>
      ) : targets.length === 0 ? (
        !creating && <p className="text-sm text-muted-foreground">{t('export.targets.empty')}</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {targets.map((target) =>
            editingId === target.id ? (
              <li key={target.id}>
                <EditTarget
                  target={target}
                  onDone={() => {
                    setEditingId(null)
                  }}
                />
              </li>
            ) : (
              <TargetRow
                key={target.id}
                target={target}
                onEdit={() => {
                  setEditingId(target.id)
                }}
              />
            ),
          )}
        </ul>
      )}
    </div>
  )
}

function useInvalidateTargets() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: getListExportTargetsQueryKey() })
}

const demoKinds: TargetKind[] = ['google_sheets']

function CreateTarget({ kinds, onDone }: { kinds?: TargetKind[]; onDone: () => void }) {
  const { t } = useTranslation()
  const invalidate = useInvalidateTargets()
  const create = useCreateExportTarget({
    mutation: {
      onSuccess: async () => {
        await invalidate()
        onDone()
      },
    },
  })
  return (
    <TargetForm
      kinds={kinds}
      submitLabel={
        create.isPending ? t('export.targets.actions.creating') : t('export.targets.actions.create')
      }
      busy={create.isPending}
      error={create.isError ? saveErrorOf(create.error) : null}
      onChange={create.reset}
      onCancel={onDone}
      onSubmit={(data) => {
        create.mutate({ data })
      }}
    />
  )
}

function EditTarget({ target, onDone }: { target: ExportTargetOut; onDone: () => void }) {
  const { t } = useTranslation()
  const invalidate = useInvalidateTargets()
  const update = useUpdateExportTarget({
    mutation: {
      onSuccess: async () => {
        await invalidate()
        onDone()
      },
    },
  })
  return (
    <TargetForm
      initial={target}
      submitLabel={
        update.isPending ? t('export.targets.actions.saving') : t('export.targets.actions.save')
      }
      busy={update.isPending}
      error={update.isError ? saveErrorOf(update.error) : null}
      onChange={update.reset}
      onCancel={onDone}
      onSubmit={(data) => {
        update.mutate({ targetId: target.id, data })
      }}
    />
  )
}

function TargetRow({ target, onEdit }: { target: ExportTargetOut; onEdit: () => void }) {
  const { t } = useTranslation()
  const invalidate = useInvalidateTargets()
  const toggle = useUpdateExportTarget({ mutation: { onSettled: invalidate } })
  const remove = useDeleteExportTarget({ mutation: { onSuccess: invalidate } })
  const busy = toggle.isPending || remove.isPending

  return (
    <li className="flex flex-col gap-2 rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{target.name}</span>
            <Badge variant={target.enabled ? 'success' : 'outline'}>
              {target.enabled ? t('export.targets.enabled') : t('export.targets.disabled')}
            </Badge>
            <Badge variant="outline">{t(`export.targets.kinds.${target.config.kind}`)}</Badge>
          </div>
          <TargetDetails config={target.config} />
        </div>
        <div className="flex gap-2">
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={() => {
              toggle.mutate({ targetId: target.id, data: withEnabled(target, !target.enabled) })
            }}
          >
            {target.enabled
              ? t('export.targets.actions.disable')
              : t('export.targets.actions.enable')}
          </Button>
          <Button size="sm" variant="outline" disabled={busy} onClick={onEdit}>
            {t('export.targets.actions.edit')}
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={() => {
              if (
                window.confirm(t('export.targets.actions.confirmDelete', { name: target.name }))
              ) {
                remove.mutate({ targetId: target.id })
              }
            }}
          >
            {remove.isPending
              ? t('export.targets.actions.deleting')
              : t('export.targets.actions.delete')}
          </Button>
        </div>
      </div>
      {toggle.isError && (
        <p role="alert" className="text-sm text-destructive">
          {t('export.targets.errors.failed')}
        </p>
      )}
      {remove.isError && (
        <p role="alert" className="text-sm text-destructive">
          {t(`export.targets.errors.delete.${deleteErrorOf(remove.error)}`)}
        </p>
      )}
    </li>
  )
}

function TargetDetails({ config }: { config: ExportTargetOut['config'] }) {
  const { t } = useTranslation()
  if (config.kind === 'webhook') {
    return (
      <>
        <span className="truncate text-sm text-muted-foreground" title={config.url}>
          {config.url}
        </span>
        <span className="text-xs text-muted-foreground">
          {config.has_secret ? t('export.targets.signed') : t('export.targets.unsigned')}
        </span>
      </>
    )
  }
  return (
    <>
      <a
        href={spreadsheetUrl(config.spreadsheet_id)}
        target="_blank"
        rel="noreferrer"
        className="truncate text-sm text-muted-foreground underline-offset-4 hover:underline"
      >
        {t('export.targets.sheets.open')}
      </a>
      <span className="text-xs text-muted-foreground">
        {config.lines_sheet
          ? t('export.targets.sheets.withLines', {
              invoices: config.invoices_sheet,
              lines: config.lines_sheet,
            })
          : t('export.targets.sheets.invoicesOnly', { invoices: config.invoices_sheet })}
      </span>
    </>
  )
}
