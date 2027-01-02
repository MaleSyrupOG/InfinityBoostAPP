import type { ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import PageTitle from '../../components/PageTitle'
import { advertiserApi, advertiserPaymentsApi } from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import { parseDiscordRoles } from '../../utils/discord'
import { hasRole } from '../../services/api/auth'
import type { AdvertiserPayment } from '../../services/api'
import { Loading } from '../../components/InfinityLoader'
import { ActivePayouts, NoPayouts, PayoutRow } from '../../components/MyPayouts'
import OrderNumber from '../../components/OrderNumber'
import BlockTitle from '../../components/ui/BlockTitle'
import { FailedQuery } from '../../components/ui/QueryError'
import { debtText } from '../../utils/handOver'
import { WHERE_THE_CODE_IS } from '../../utils/payouts'

/** Whose gold it was, when no admin gave it: they kept it of an order that they collected, or they gave it back. It goes on after the amount. */
function whereFrom({ kind, kept_order_number: number, kept_order_cancelled }: AdvertiserPayment): ReactNode {
  const order = number && <OrderNumber number={number} />
  if (kind === 'paid_back') return <>paid back{order && <>, kept from {order}</>}</>
  return kind === 'kept' && <>kept from {order}{kept_order_cancelled && ', which was cancelled'}</>
}

/** What a payout that is confirmed changes, here and in the rest of the panel. */
const KEYS = ['advertiser-payments', 'advertiser-earnings', 'advertiser-orders']

function PaymentsPage() {
  const { isAuthenticated, user } = useAuth()

  const hasAccess = isAuthenticated && (
    hasRole(user, 'advertiser') || hasRole(user, 'admin') ||
    parseDiscordRoles(user?.discord_roles).includes(import.meta.env.VITE_ADVERTISER_ROLE_ID)
  )

  const payoutsQuery = useQuery({
    queryKey: ['advertiser-payments'],
    queryFn: () => advertiserPaymentsApi.getMyPayments(),
    enabled: hasAccess,
    refetchInterval: 10000,
  })

  const payouts = payoutsQuery.data?.data
  const { data: earningsData } = useQuery({
    queryKey: ['advertiser-earnings'],
    queryFn: () => advertiserApi.getEarnings(),
    enabled: hasAccess,
  })
  const owes = earningsData?.data?.owes ?? 0

  return (
    <div className="space-y-6">
      <PageTitle />

      {owes > 0 && (
        <p role="status" className="bg-red-500/10 border border-red-500/50 rounded-lg p-4 text-sm text-red-400 break-words">
          {debtText(owes, earningsData?.data?.pay_back_to)}
        </p>
      )}

      {/* An admin can give the code before they say that they sent the gold */}
      {!!payouts?.pending?.length && (
        <ActivePayouts payouts={payouts.pending} takesCode={['awaiting_confirmation', 'pending']} whereItIs={WHERE_THE_CODE_IS.advertiser} confirm={advertiserPaymentsApi.confirm} keys={KEYS} />
      )}

      <section aria-labelledby="payout-history" className="card p-4 sm:p-6">
        <BlockTitle id="payout-history">Payout History</BlockTitle>
        {payoutsQuery.isLoading ? <Loading>Loading your payouts...</Loading>
          : payoutsQuery.isLoadingError ? <FailedQuery query={payoutsQuery} what="your payouts" />
            : payouts?.confirmed?.length ? <ul>{payouts.confirmed.map((payout) => <PayoutRow key={payout.id} payout={payout} what={whereFrom(payout)} />)}</ul>
              : <NoPayouts />}
      </section>
    </div>
  )
}

export default PaymentsPage
