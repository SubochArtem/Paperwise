import { keepPreviousData, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import {
  getListOrdersQueryKey,
  useCreateOrder,
  useListOrders,
} from '@/api/generated/billing/billing'
import type { OrderOut, OrderStatus, PackageOut } from '@/api/generated/model'
import { ApiError } from '@/api/client'
import { useCurrentUser } from '@/auth/session'
import { openPaymentPage } from '@/billing/payment-page'
import { type Quota, usePackages, useQuota } from '@/billing/quota'
import { Pagination } from '@/components/pagination'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { formatCost } from '@/dashboard/format'
import { formatDateTime } from '@/documents/format'

const PAGE_SIZE = 25
const PENDING_POLL_MS = 10_000
// An invoice that was never opened stays pending for good, so old ones are not polled.
const PENDING_POLL_WINDOW_MS = 24 * 60 * 60 * 1000

interface Props {
  page: number
  onPage: (page: number) => void
}

export function BillingPage({ page, onPage }: Props) {
  const { t } = useTranslation()
  const isDemo = useCurrentUser()?.role === 'demo'
  return (
    <section className="flex max-w-6xl flex-col gap-8">
      <header className="flex flex-col gap-1">
        <h1 className="text-3xl font-bold">{t('nav.billing')}</h1>
        <p className="text-muted-foreground">{t('pages.billing')}</p>
      </header>
      {isDemo ? (
        <CustomerBilling page={page} onPage={onPage} />
      ) : (
        <p className="text-sm text-muted-foreground">{t('billing.unlimited')}</p>
      )}
    </section>
  )
}

function CustomerBilling({ page, onPage }: Props) {
  const offset = (page - 1) * PAGE_SIZE
  const orders = useListOrders(
    { limit: PAGE_SIZE, offset },
    {
      query: {
        placeholderData: keepPreviousData,
        // The payment is confirmed by a webhook some minutes after the user comes back.
        staleTime: 0,
        refetchInterval: (query) =>
          query.state.data?.status === 200 && query.state.data.data.items.some(awaitsPayment)
            ? PENDING_POLL_MS
            : false,
      },
    },
  )
  const list = orders.data?.status === 200 ? orders.data.data : undefined
  const quota = useQuota(list?.items.some(awaitsPayment) ? PENDING_POLL_MS : false)

  return (
    <>
      {quota && <BalanceTile quota={quota} />}
      <Packages />
      <OrderHistory
        items={list?.items}
        total={list?.total ?? 0}
        isError={orders.isError}
        offset={offset}
        onPage={(step) => {
          onPage(page + step)
        }}
      />
    </>
  )
}

function awaitsPayment(order: OrderOut): boolean {
  return (
    order.status === 'pending' &&
    Date.now() - new Date(order.created_at).getTime() < PENDING_POLL_WINDOW_MS
  )
}

function BalanceTile({ quota }: { quota: Quota }) {
  const { t, i18n } = useTranslation()
  return (
    <div className="flex flex-col gap-1 rounded-xl border bg-card p-4">
      <h2 className="text-sm text-muted-foreground">{t('billing.balance.title')}</h2>
      <p className="text-3xl font-bold">{quota.remaining.toLocaleString(i18n.language)}</p>
      <p className="text-xs text-muted-foreground">
        {t('billing.balance.details', {
          free: Math.max(0, quota.remaining - quota.purchased).toLocaleString(i18n.language),
          purchased: quota.purchased.toLocaleString(i18n.language),
        })}
      </p>
    </div>
  )
}

function Packages() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const { packages, enabled, isError, isPending } = usePackages()
  const create = useCreateOrder({
    mutation: {
      onSuccess: (response) => {
        if (response.status === 201 && response.data.payment_url)
          openPaymentPage(response.data.payment_url)
      },
      onSettled: () => queryClient.invalidateQueries({ queryKey: getListOrdersQueryKey() }),
    },
  })
  const buying = create.isPending ? create.variables.data.package : undefined

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="text-lg font-semibold">{t('billing.packages.title')}</h2>
        <p className="text-sm text-muted-foreground">{t('billing.packages.description')}</p>
      </div>
      {isPending ? (
        <p className="text-sm text-muted-foreground">{t('billing.loading')}</p>
      ) : isError ? (
        <p className="text-sm text-destructive">{t('billing.packages.loadError')}</p>
      ) : (
        <>
          {!enabled && <p className="text-sm">{t('billing.packages.disabled')}</p>}
          <ul className="grid gap-3 md:grid-cols-3">
            {packages.map((item) => (
              <PackageCard
                key={item.code}
                item={item}
                disabled={!enabled || create.isPending}
                buying={buying === item.code}
                onBuy={() => {
                  create.mutate({ data: { package: item.code } })
                }}
              />
            ))}
          </ul>
          {enabled && (
            <p className="text-sm text-muted-foreground">{t('billing.packages.minimumHint')}</p>
          )}
        </>
      )}
      {create.isError && (
        <p role="alert" className="text-sm text-destructive">
          {create.error instanceof ApiError && create.error.status === 429
            ? t('billing.packages.tooMany')
            : t('billing.packages.failed')}
        </p>
      )}
    </div>
  )
}

interface PackageCardProps {
  item: PackageOut
  disabled: boolean
  buying: boolean
  onBuy: () => void
}

function PackageCard({ item, disabled, buying, onBuy }: PackageCardProps) {
  const { t, i18n } = useTranslation()
  const documents = item.documents.toLocaleString(i18n.language)
  const price = formatCost(item.price_usd, i18n.language)
  return (
    <li className="flex flex-col gap-4 rounded-xl border bg-card p-5">
      <div className="flex flex-col gap-1">
        <h3 className="font-medium">{t('billing.packages.documents', { documents })}</h3>
        <p className="text-3xl font-bold">{price}</p>
        <p className="text-xs text-muted-foreground">
          {t('billing.packages.perDocument', {
            price: formatCost(String(Number(item.price_usd) / item.documents), i18n.language),
          })}
        </p>
      </div>
      <Button
        disabled={disabled}
        aria-label={t('billing.packages.buyLabel', { documents, price })}
        onClick={onBuy}
      >
        {buying ? t('billing.packages.buying') : t('billing.packages.buy')}
      </Button>
    </li>
  )
}

interface OrderHistoryProps {
  items: OrderOut[] | undefined
  total: number
  isError: boolean
  offset: number
  onPage: (step: number) => void
}

function SupportLink({ email }: { email: string }) {
  return (
    <a href={`mailto:${email}`} className="text-primary hover:underline">
      {email}
    </a>
  )
}

function OrderHistory({ items, total, isError, offset, onPage }: OrderHistoryProps) {
  const { t } = useTranslation()
  const { supportEmail } = usePackages()
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="text-lg font-semibold">{t('billing.orders.title')}</h2>
        {supportEmail && (
          <p className="text-sm text-muted-foreground">
            {t('billing.orders.support')} <SupportLink email={supportEmail} />
          </p>
        )}
      </div>
      {isError ? (
        <p className="text-sm text-destructive">{t('billing.orders.loadError')}</p>
      ) : !items ? (
        <p className="text-sm text-muted-foreground">{t('billing.loading')}</p>
      ) : items.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t('billing.orders.empty')}</p>
      ) : (
        <>
          <div className="overflow-x-auto rounded-xl border bg-card">
            <table className="w-full text-sm">
              <thead className="bg-muted/50 text-left text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 font-medium">{t('billing.orders.columns.created')}</th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('billing.orders.columns.documents')}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">
                    {t('billing.orders.columns.price')}
                  </th>
                  <th className="px-3 py-2 font-medium">{t('billing.orders.columns.status')}</th>
                  <th className="px-3 py-2">
                    <span className="sr-only">{t('billing.orders.columns.actions')}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {items.map((order) => (
                  <OrderRow key={order.id} order={order} />
                ))}
              </tbody>
            </table>
          </div>
          <Pagination offset={offset} count={items.length} total={total} onPage={onPage} />
        </>
      )}
    </div>
  )
}

const statusVariants = {
  pending: 'outline',
  paid: 'success',
  underpaid: 'attention',
  expired: 'secondary',
  failed: 'danger',
} as const satisfies Record<OrderStatus, string>

function OrderRow({ order }: { order: OrderOut }) {
  const { t, i18n } = useTranslation()
  const price = formatCost(order.price_usd, i18n.language)
  return (
    <tr className="border-t align-top">
      <td className="px-3 py-2 whitespace-nowrap">
        {formatDateTime(order.created_at, i18n.language)}
      </td>
      <td className="px-3 py-2 text-right tabular-nums">
        {order.documents.toLocaleString(i18n.language)}
      </td>
      <td className="px-3 py-2 text-right tabular-nums">{price}</td>
      <td className="px-3 py-2">
        <Badge variant={statusVariants[order.status]}>
          {t(`billing.orders.status.${order.status}`)}
        </Badge>
        {order.status === 'underpaid' && (
          <p className="mt-1 max-w-md text-xs text-muted-foreground">
            {t('billing.orders.underpaidHint', {
              paid: formatCost(order.paid_usd, i18n.language),
              price,
              id: order.id,
            })}
          </p>
        )}
      </td>
      <td className="px-3 py-2 text-right">
        {order.status === 'pending' && order.payment_url && (
          <a
            href={order.payment_url}
            className="font-medium whitespace-nowrap text-primary hover:underline"
          >
            {t('billing.orders.pay')}
          </a>
        )}
      </td>
    </tr>
  )
}
