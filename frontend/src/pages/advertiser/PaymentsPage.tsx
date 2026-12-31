import PageTitle from '../../components/PageTitle'
import { formatDateTime, formatGold } from '../../utils/format'
import { useState, type ReactNode } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { advertiserApi, advertiserPaymentsApi } from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import { parseDiscordRoles } from '../../utils/discord'
import { hasRole } from '../../services/api/auth'
import type { AdvertiserPayment } from '../../services/api'
import EmptyState from '../../components/EmptyState'
import OrderNumber from '../../components/OrderNumber'
import { FailedQuery } from '../../components/ui/QueryError'
import StatusBadge from '../../components/ui/StatusBadge'
import { apiReason } from '../../utils/apiError'
import { debtText } from '../../utils/handOver'
import { CODE_EXAMPLE } from '../../utils/payouts'

/** Whose gold it was: an admin gave it, they kept it of an order that they collected, or they gave it back. */
function whereFrom({ kind, kept_order_number: number, kept_order_cancelled, admin_name }: AdvertiserPayment): ReactNode {
  const order = number && <OrderNumber number={number} />
  if (kind === 'paid_back') return <>Paid back{order && <>, kept from {order}</>}</>
  if (kind !== 'kept') return `From: ${admin_name}`
  return <>Kept from {order}{kept_order_cancelled && ', which was cancelled'}</>
}

function PaymentsPage() {
  const { isAuthenticated, user } = useAuth()
  const queryClient = useQueryClient()
  const [paymentCode, setPaymentCode] = useState('')

  const hasAccess = isAuthenticated && (
    hasRole(user, 'advertiser') || hasRole(user, 'admin') ||
    parseDiscordRoles(user?.discord_roles).includes(import.meta.env.VITE_ADVERTISER_ROLE_ID)
  )

  const paymentsQuery = useQuery({
    queryKey: ['advertiser-payments'],
    queryFn: () => advertiserPaymentsApi.getMyPayments(),
    enabled: hasAccess,
    refetchInterval: 10000,
  })

  const payments = paymentsQuery.data?.data
  const { data: earningsData } = useQuery({
    queryKey: ['advertiser-earnings'],
    queryFn: () => advertiserApi.getEarnings(),
    enabled: hasAccess,
  })
  const owes = earningsData?.data?.owes ?? 0

  const confirmPaymentMutation = useMutation({
    mutationFn: advertiserPaymentsApi.confirm,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['advertiser-payments'] })
      queryClient.invalidateQueries({ queryKey: ['advertiser-earnings'] })
      setPaymentCode('')
      toast.success('Payout confirmed!')
    },
    onError: (error: any) => {
      toast.error(apiReason(error, 'Failed to confirm payout'))
    },
  })

  const handleConfirmPayment = (e: React.FormEvent) => {
    e.preventDefault()
    if (!paymentCode) return
    confirmPaymentMutation.mutate(paymentCode)
  }

  return (
    <div>
      <PageTitle className="mb-4" />

      {owes > 0 && (
        <p role="status" className="bg-red-500/10 border border-red-500/50 rounded p-4 mb-6 text-sm text-red-400 break-words">
          {debtText(owes, earningsData?.data?.pay_back_to)}
        </p>
      )}

      {/* Payout Confirmation */}
      <div className="bg-gray-700/50 rounded-lg p-4 mb-6">
        <h3 className="font-medium mb-2">Confirm Payout</h3>
        <p className="text-sm text-gray-400 mb-3">
          Enter the payout code you received from an admin to confirm your payout.
        </p>
        <form onSubmit={handleConfirmPayment} className="flex gap-2">
          <input
            type="text"
            value={paymentCode}
            onChange={(e) => setPaymentCode(e.target.value.toUpperCase())}
            placeholder={CODE_EXAMPLE}
            className="flex-1 min-w-0 bg-gray-800 border border-gray-600 rounded px-3 py-2 font-mono"
          />
          <button
            type="submit"
            disabled={!paymentCode || confirmPaymentMutation.isPending}
            className="bg-green-600 text-white px-4 py-2 rounded hover:bg-green-500 disabled:opacity-50"
          >
            {confirmPaymentMutation.isPending ? 'Confirming...' : 'Confirm'}
          </button>
        </form>
      </div>

      {/* Active Payouts */}
      {paymentsQuery.isLoading ? (
        <div className="text-center py-8 text-gray-400">Loading payouts...</div>
      ) : paymentsQuery.isLoadingError ? (
        <FailedQuery query={paymentsQuery} what="your payouts" />
      ) : (
        <>
          {payments?.pending && payments.pending.length > 0 && (
            <div className="mb-6">
              <h3 className="font-medium mb-3 text-yellow-400">Active Payouts</h3>
              <div className="space-y-2">
                {payments.pending.map((payment: AdvertiserPayment) => (
                  <div key={payment.id} className="bg-gray-700/30 rounded p-3 flex justify-between items-center">
                    <div>
                      <div className="font-medium text-wow-gold">{formatGold(payment.amount)}</div>
                      <div className="text-xs text-gray-400">From: {payment.admin_name}</div>
                    </div>
                    <div className="text-right">
                      <StatusBadge kind="payout" status={payment.status} />
                      <div className="text-xs text-gray-500 mt-1">
                        Expires: {formatDateTime(payment.expires_at)}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Confirmed Payouts */}
          {payments?.confirmed && payments.confirmed.length > 0 && (
            <div>
              <h3 className="font-medium mb-3 text-green-400">Payout History</h3>
              <div className="space-y-2">
                {payments.confirmed.map((payment: AdvertiserPayment) => (
                  <div key={payment.id} className="bg-gray-700/30 rounded p-3 flex justify-between items-center">
                    <div>
                      <div className={`font-medium ${payment.amount < 0 ? 'text-red-400' : 'text-green-400'}`}>{formatGold(payment.amount)}</div>
                      <div className="text-xs text-gray-400">{whereFrom(payment)}</div>
                    </div>
                    <div className="text-right">
                      <StatusBadge kind="payout" status="confirmed" />
                      <div className="text-xs text-gray-500 mt-1">
                        {payment.confirmed_at ? formatDateTime(payment.confirmed_at) : ''}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {(!payments?.pending?.length && !payments?.confirmed?.length) && (
            <EmptyState
              variant="earnings"
              title="No Payouts Yet"
              description="Your payout history will appear here once you start receiving payouts."
            />
          )}

          {/* Total Earned */}
          {payments && (
            <div className="mt-6 pt-4 border-t border-gray-700">
              <div className="flex justify-between items-center">
                <span className="text-gray-400">Total Confirmed Payouts:</span>
                <span className="text-2xl font-bold text-green-400">{formatGold(payments.total_earned)}</span>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}

export default PaymentsPage
