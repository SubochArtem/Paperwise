import { useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from '@tanstack/react-router'
import { ArrowLeft } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ApiError } from '@/api/client'
import {
  getGetCounterpartyQueryKey,
  getListCounterpartiesQueryKey,
  getListCounterpartyDocumentsQueryKey,
  useCreateCounterparty,
  useDeleteCounterparty,
  useGetCounterparty,
  useUpdateCounterparty,
} from '@/api/generated/counterparties/counterparties'
import type { CounterpartyOut } from '@/api/generated/model'
import { Button } from '@/components/ui/button'
import { CounterpartyDocuments } from '@/counterparties/counterparty-documents'
import { CounterpartyForm } from '@/counterparties/counterparty-form'
import { saveErrorOf } from '@/counterparties/form'

function BackLink() {
  const { t } = useTranslation()
  return (
    <Link
      to="/counterparties"
      className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
    >
      <ArrowLeft className="size-4" aria-hidden />
      {t('counterparties.back')}
    </Link>
  )
}

export function NewCounterpartyPage() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const create = useCreateCounterparty({
    mutation: {
      onSuccess: async (response) => {
        await queryClient.invalidateQueries({ queryKey: getListCounterpartiesQueryKey() })
        if (response.status !== 201) return
        await navigate({
          to: '/counterparties/$counterpartyId',
          params: { counterpartyId: response.data.id },
        })
      },
    },
  })

  return (
    <section className="flex max-w-2xl flex-col gap-6">
      <header className="flex flex-col gap-2">
        <BackLink />
        <h1 className="text-3xl font-bold">{t('counterparties.newTitle')}</h1>
      </header>
      <CounterpartyForm
        submitLabel={
          create.isPending
            ? t('counterparties.actions.creating')
            : t('counterparties.actions.create')
        }
        busy={create.isPending}
        error={create.error ? saveErrorOf(create.error) : null}
        onChange={create.reset}
        onSubmit={(data) => {
          create.mutate({ data })
        }}
      />
    </section>
  )
}

export function CounterpartyPage({ counterpartyId }: { counterpartyId: string }) {
  const { t } = useTranslation()
  const { data, isPending, error } = useGetCounterparty(counterpartyId)

  if (isPending)
    return <p className="text-sm text-muted-foreground">{t('counterparties.loading')}</p>
  if (data?.status !== 200) {
    const notFound = error instanceof ApiError && error.status === 404
    return (
      <div className="flex flex-col items-start gap-3">
        <BackLink />
        <p className={notFound ? 'text-sm text-muted-foreground' : 'text-sm text-destructive'}>
          {notFound ? t('counterparties.notFound') : t('counterparties.loadError')}
        </p>
      </div>
    )
  }
  return <CounterpartyDetails key={data.data.id} counterparty={data.data} />
}

function CounterpartyDetails({ counterparty }: { counterparty: CounterpartyOut }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [saved, setSaved] = useState(false)
  const listKey = getListCounterpartiesQueryKey()

  const update = useUpdateCounterparty({
    mutation: {
      onSuccess: async (response) => {
        if (response.status === 200) {
          queryClient.setQueryData(getGetCounterpartyQueryKey(counterparty.id), response)
        }
        setSaved(true)
        await queryClient.invalidateQueries({ queryKey: listKey })
      },
    },
  })
  const remove = useDeleteCounterparty({
    mutation: {
      onSuccess: async () => {
        queryClient.removeQueries({ queryKey: getGetCounterpartyQueryKey(counterparty.id) })
        queryClient.removeQueries({
          queryKey: getListCounterpartyDocumentsQueryKey(counterparty.id),
        })
        await queryClient.invalidateQueries({ queryKey: listKey })
        await navigate({ to: '/counterparties' })
      },
    },
  })

  return (
    <section className="flex max-w-5xl flex-col gap-8">
      <header className="flex flex-col gap-2">
        <BackLink />
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h1 className="text-3xl font-bold">{counterparty.name}</h1>
          <Button
            type="button"
            variant="outline"
            disabled={remove.isPending}
            onClick={() => {
              if (
                window.confirm(
                  t('counterparties.actions.confirmDelete', { name: counterparty.name }),
                )
              ) {
                remove.mutate({ counterpartyId: counterparty.id })
              }
            }}
          >
            {remove.isPending
              ? t('counterparties.actions.deleting')
              : t('counterparties.actions.delete')}
          </Button>
        </div>
        {remove.isError && (
          <p role="alert" className="text-sm text-destructive">
            {t('counterparties.errors.deleteFailed')}
          </p>
        )}
      </header>

      <div className="max-w-2xl">
        <CounterpartyForm
          initial={counterparty}
          submitLabel={
            update.isPending ? t('counterparties.actions.saving') : t('counterparties.actions.save')
          }
          busy={update.isPending}
          error={update.error ? saveErrorOf(update.error) : null}
          saved={saved}
          onChange={() => {
            setSaved(false)
            update.reset()
          }}
          onSubmit={(data) => {
            setSaved(false)
            update.mutate({ counterpartyId: counterparty.id, data })
          }}
        />
      </div>

      <div className="flex flex-col gap-3">
        <h2 className="text-lg font-semibold">{t('counterparties.history.title')}</h2>
        <CounterpartyDocuments counterpartyId={counterparty.id} />
      </div>
    </section>
  )
}
