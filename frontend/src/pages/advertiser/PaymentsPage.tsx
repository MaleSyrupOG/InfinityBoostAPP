import { formatDateTime, formatGold } from '../../utils/format'
import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { advertiserPaymentsApi } from '../../services/api'
import { useAuth } from '../../context/AuthContext'
import { parseDiscordRoles } from '../../utils/discord'
import { hasRole } from '../../services/api/auth'
import type { AdvertiserPayment } from '../../services/api'
import EmptyState from '../../components/EmptyState'
import { SEO } from '../../components/SEO'
import { apiReason } from '../../utils/apiError'

function PaymentsPage() {
  const { isAuthenticated, user } = useAuth()
  const queryClient = useQueryClient()
  const [paymentCode, setPaymentCode] = useState('')

  const hasAccess = isAuthenticated && (
    hasRole(user, 'advertiser') || hasRole(user, 'admin') ||
    parseDiscordRoles(user?.discord_roles).includes(import.meta.env.VITE_ADVERTISER_ROLE_ID)
  )

  const { data: paymentsData, isLoading: paymentsLoading } = useQuery({
    queryKey: ['advertiser-payments'],
    queryFn: () => advertiserPaymentsApi.getMyPayments(),
    enabled: hasAccess,
    refetchInterval: 10000,
  })

  const payments = paymentsData?.data

  const confirmPaymentMutation = useMutation({
    mutationFn: advertiserPaymentsApi.confirm,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['advertiser-payments'] })
      queryClient.invalidateQueries({ queryKey: ['advertiser-earnings'] })
      setPaymentCode('')
      toast.success('Payment confirmed successfully!')
    },
    onError: (error: any) => {
      toast.error(apiReason(error, 'Failed to confirm payment'))
    },
  })

  const handleConfirmPayment = (e: React.FormEvent) => {
    e.preventDefault()
    if (!paymentCode) return
    confirmPaymentMutation.mutate(paymentCode)
  }

  return (
    <div>
      <SEO title="Payments" description="View your advertiser earnings and payments." keywords="advertiser, payments" noIndex />
      <h2 className="text-xl font-bold mb-4">Earnings & Payments</h2>

      {/* Payment Confirmation */}
      <div className="bg-gray-700/50 rounded-lg p-4 mb-6">
        <h3 className="font-medium mb-2">Confirm Payment</h3>
        <p className="text-sm text-gray-400 mb-3">
          Enter the payment code you received from an admin to confirm your payment.
        </p>
        <form onSubmit={handleConfirmPayment} className="flex gap-2">
          <input
            type="text"
            value={paymentCode}
            onChange={(e) => setPaymentCode(e.target.value.toUpperCase())}
            placeholder="PAY-XXXXXX"
            className="flex-1 bg-gray-800 border border-gray-600 rounded px-3 py-2 font-mono"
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

      {/* Pending Payments */}
      {paymentsLoading ? (
        <div className="text-center py-8 text-gray-400">Loading payments...</div>
      ) : (
        <>
          {payments?.pending && payments.pending.length > 0 && (
            <div className="mb-6">
              <h3 className="font-medium mb-3 text-yellow-400">Pending Payments</h3>
              <div className="space-y-2">
                {payments.pending.map((payment: AdvertiserPayment) => (
                  <div key={payment.id} className="bg-gray-700/30 rounded p-3 flex justify-between items-center">
                    <div>
                      <div className="font-medium text-wow-gold">{formatGold(payment.amount)}</div>
                      <div className="text-xs text-gray-400">From: {payment.admin_name}</div>
                    </div>
                    <div className="text-right">
                      <span className={`text-xs px-2 py-1 rounded ${
                        payment.status === 'awaiting_confirmation'
                          ? 'bg-yellow-500/20 text-yellow-400'
                          : 'bg-blue-500/20 text-blue-400'
                      }`}>
                        {payment.status.toUpperCase().replace('_', ' ')}
                      </span>
                      <div className="text-xs text-gray-500 mt-1">
                        Expires: {formatDateTime(payment.expires_at)}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Confirmed Payments */}
          {payments?.confirmed && payments.confirmed.length > 0 && (
            <div>
              <h3 className="font-medium mb-3 text-green-400">Payment History</h3>
              <div className="space-y-2">
                {payments.confirmed.map((payment: AdvertiserPayment) => (
                  <div key={payment.id} className="bg-gray-700/30 rounded p-3 flex justify-between items-center">
                    <div>
                      <div className="font-medium text-green-400">{formatGold(payment.amount)}</div>
                      <div className="text-xs text-gray-400">From: {payment.admin_name}</div>
                    </div>
                    <div className="text-right">
                      <span className="text-xs px-2 py-1 rounded bg-green-500/20 text-green-400">
                        CONFIRMED
                      </span>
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
              title="No Payments Yet"
              description="Your payment history will appear here once you start receiving payments."
            />
          )}

          {/* Total Earned */}
          {payments && (
            <div className="mt-6 pt-4 border-t border-gray-700">
              <div className="flex justify-between items-center">
                <span className="text-gray-400">Total Confirmed Payments:</span>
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
