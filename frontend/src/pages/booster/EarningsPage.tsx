import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { boosterPaymentsApi } from '../../services/api'
import EmptyState from '../../components/EmptyState'
import { SEO } from '../../components/SEO'

export default function EarningsPage() {
  const { isAuthenticated, user } = useAuth()
  const queryClient = useQueryClient()
  const [paymentCode, setPaymentCode] = useState('')

  const enabled = isAuthenticated && (user?.role === 'booster' || user?.role === 'admin')

  // Fetch my payments (earnings)
  const { data: myPaymentsData, isLoading: paymentsLoading } = useQuery({
    queryKey: ['my-payments'],
    queryFn: () => boosterPaymentsApi.getMyPayments(),
    enabled,
    refetchInterval: 10000,
  })

  // Confirm payment mutation
  const confirmPaymentMutation = useMutation({
    mutationFn: (code: string) => boosterPaymentsApi.confirm(code),
    onSuccess: () => {
      setPaymentCode('')
      queryClient.invalidateQueries({ queryKey: ['my-payments'] })
    },
  })

  return (
    <div className="space-y-6">
      <SEO title="Earnings" description="View your booster earnings and payments." keywords="earnings, payments" noIndex />
      {/* Confirm Payment Card */}
      <div className="card p-6">
        <h2 className="text-xl font-bold mb-4">Confirm Payment</h2>
        <p className="text-gray-400 mb-4">
          Enter the payment code you received from the admin to confirm your payment.
        </p>

        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (paymentCode.trim()) {
              confirmPaymentMutation.mutate(paymentCode.trim())
            }
          }}
          className="flex gap-3"
        >
          <input
            type="text"
            value={paymentCode}
            onChange={(e) => setPaymentCode(e.target.value.toUpperCase())}
            placeholder="Enter code (e.g., PAY-ABC123)"
            className="flex-1 bg-wow-accent border border-gray-600 rounded px-4 py-3 font-mono text-lg tracking-wider"
          />
          <button
            type="submit"
            disabled={!paymentCode.trim() || confirmPaymentMutation.isPending}
            className="bg-green-600 hover:bg-green-700 px-6 py-3 rounded font-bold disabled:opacity-50"
          >
            {confirmPaymentMutation.isPending ? 'Confirming...' : 'Confirm'}
          </button>
        </form>

        {confirmPaymentMutation.isError && (
          <div className="mt-3 text-red-400 text-sm">
            {(confirmPaymentMutation.error as any)?.response?.data?.detail || 'Failed to confirm payment'}
          </div>
        )}

        {confirmPaymentMutation.isSuccess && (
          <div className="mt-3 text-green-400 text-sm">
            Payment confirmed successfully!
          </div>
        )}
      </div>

      {/* Payment Summary */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="card p-6 text-center">
          <div className="text-3xl font-bold text-green-400">
            {myPaymentsData?.data?.total_earned?.toLocaleString() || 0}g
          </div>
          <div className="text-gray-400 mt-1">Total Earned</div>
        </div>
        <div className="card p-6 text-center">
          <div className="text-3xl font-bold text-yellow-400">
            {myPaymentsData?.data?.pending?.length || 0}
          </div>
          <div className="text-gray-400 mt-1">Pending Payments</div>
        </div>
        <div className="card p-6 text-center">
          <div className="text-3xl font-bold text-blue-400">
            {myPaymentsData?.data?.confirmed?.length || 0}
          </div>
          <div className="text-gray-400 mt-1">Confirmed</div>
        </div>
      </div>

      {/* Pending Payments */}
      {(myPaymentsData?.data?.pending?.length ?? 0) > 0 && (
        <div className="card p-6">
          <h3 className="text-lg font-bold mb-4 text-yellow-400">Pending Payments</h3>
          <div className="space-y-3">
            {myPaymentsData?.data?.pending?.map((payment: any) => (
              <div key={payment.id} className="bg-wow-accent rounded-lg p-4 flex items-center justify-between">
                <div>
                  <div className="text-wow-gold font-bold text-lg">{payment.amount?.toLocaleString()}g</div>
                  <div className="text-sm text-gray-400">
                    From {payment.admin_name} - {new Date(payment.created_at).toLocaleDateString()}
                  </div>
                </div>
                <span className={`px-3 py-1 rounded text-sm ${
                  payment.status === 'awaiting_confirmation'
                    ? 'bg-yellow-500/20 text-yellow-400'
                    : 'bg-blue-500/20 text-blue-400'
                }`}>
                  {payment.status === 'awaiting_confirmation' ? 'Enter Code' : payment.status}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Confirmed Payments */}
      <div className="card p-6">
        <h3 className="text-lg font-bold mb-4 text-green-400">Payment History</h3>
        {paymentsLoading ? (
          <div className="text-center py-8 text-gray-400">Loading...</div>
        ) : (myPaymentsData?.data?.confirmed?.length ?? 0) > 0 ? (
          <div className="space-y-2">
            {myPaymentsData?.data?.confirmed?.slice(0, 10).map((payment: any) => (
              <div key={payment.id} className="flex items-center justify-between py-2 border-b border-gray-700">
                <div className="flex items-center gap-3">
                  <span className="text-green-400">+{payment.amount?.toLocaleString()}g</span>
                  <span className="text-gray-500 text-sm">from {payment.admin_name}</span>
                </div>
                <span className="text-sm text-gray-400">
                  {payment.confirmed_at ? new Date(payment.confirmed_at).toLocaleDateString() : '-'}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState
            variant="earnings"
            title="No Payments Yet"
            description="Complete orders and confirm payments to see your earnings history here."
          />
        )}
      </div>
    </div>
  )
}
