import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { adminApi, boosterPaymentsApi, api } from '../../../services/api'

interface EarningEntry {
  order_id: string
  order_booster_id: string | null
  order_number: string
  status: string
  service_name: string
  booster_id: string
  booster_name: string
  booster_avatar: string | null
  gold_paid: number
  booster_earnings: number
  paid_out: number
  unpaid: number
  payment_status: 'unpaid' | 'paid'
  required_boosters: number
  created_at: string
  completed_at: string | null
}

interface BoosterTotal {
  booster_id: string
  booster_name: string
  booster_avatar: string | null
  total_earnings: number
  total_paid: number
  total_unpaid: number
  order_count: number
  unpaid_order_ids: string[]
}

interface EarningsResponse {
  orders: EarningEntry[]
  booster_totals: BoosterTotal[]
}

export default function BoosterPaysTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const [initiatingPayment, setInitiatingPayment] = useState<BoosterTotal | null>(null)
  const [generatedPaymentCode, setGeneratedPaymentCode] = useState<string | null>(null)
  const [paymentCodeCopied, setPaymentCodeCopied] = useState(false)
  const [payoutOrder, setPayoutOrder] = useState<EarningEntry | null>(null)
  const [mutationError, setMutationError] = useState<string | null>(null)

  const { data: boosterEarningsData, isLoading: earningsLoading } = useQuery({
    queryKey: ['admin-booster-earnings'],
    queryFn: () => adminApi.getBoosterEarnings(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: boosterPaymentsData, isLoading: paymentsLoading } = useQuery({
    queryKey: ['admin-booster-payments'],
    queryFn: () => boosterPaymentsApi.list({ page_size: 50 }),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const earningsData: EarningsResponse | undefined = boosterEarningsData?.data

  const markBoosterPaidMutation = useMutation({
    mutationFn: ({ orderBoosterId, status }: { orderBoosterId: string; status: 'paid' | 'unpaid' }) =>
      api.patch(`/admin/order-boosters/${orderBoosterId}/payment-status`, {
        payment_status: status,
      }),
    onSuccess: () => {
      setMutationError(null)
      queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
    },
    onError: (error: Error) => {
      setMutationError(error.message || 'Failed to update payment status')
    },
  })

  const payAllBoostersMutation = useMutation({
    mutationFn: (orderId: string) => api.post(`/admin/orders/${orderId}/pay-all`),
    onSuccess: () => {
      setMutationError(null)
      queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
    },
    onError: (error: Error) => {
      setMutationError(error.message || 'Failed to pay all boosters')
    },
  })

  const initiatePaymentMutation = useMutation({
    mutationFn: (data: { booster_id: string; amount: number; notes?: string; order_ids?: string[] }) =>
      boosterPaymentsApi.initiate(data),
    onSuccess: (response) => {
      setGeneratedPaymentCode(response.data.payment_code)
      queryClient.invalidateQueries({ queryKey: ['admin-booster-payments'] })
    },
  })

  const markPaymentSentMutation = useMutation({
    mutationFn: (paymentId: string) => boosterPaymentsApi.markSent(paymentId),
    onSuccess: () => {
      setInitiatingPayment(null)
      setGeneratedPaymentCode(null)
      queryClient.invalidateQueries({ queryKey: ['admin-booster-payments'] })
      queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
    },
  })

  const cancelPaymentMutation = useMutation({
    mutationFn: (paymentId: string) => boosterPaymentsApi.cancel(paymentId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-booster-payments'] })
    },
  })

  const recordPayoutMutation = useMutation({
    mutationFn: (data: { order_id: string; gold_amount: number; character_received: string; realm_received: string; notes?: string }) =>
      adminApi.recordTransaction({
        ...data,
        type: 'payout',
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-booster-earnings'] })
      queryClient.invalidateQueries({ queryKey: ['admin-transactions'] })
      queryClient.invalidateQueries({ queryKey: ['admin-transaction-stats'] })
      setPayoutOrder(null)
    },
  })

  // Group earnings by order_id for Pay All functionality
  const orderGroups = new Map<string, EarningEntry[]>()
  for (const earning of earningsData?.orders ?? []) {
    const existing = orderGroups.get(earning.order_id) ?? []
    existing.push(earning)
    orderGroups.set(earning.order_id, existing)
  }

  return (
    <>
      <div className="space-y-4 sm:space-y-6">
        {/* Error Banner */}
        {mutationError && (
          <div className="bg-red-900/30 border border-red-500/30 rounded-lg p-3 flex items-center justify-between">
            <span className="text-red-400 text-sm">{mutationError}</span>
            <button
              onClick={() => setMutationError(null)}
              className="text-red-400 hover:text-red-300 text-sm ml-4"
            >
              Dismiss
            </button>
          </div>
        )}

        {/* Booster Totals Summary */}
        <div className="card p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold mb-4">Booster Earnings Summary</h2>
          {earningsLoading ? (
            <div className="text-center py-8 text-gray-400">Loading...</div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {earningsData?.booster_totals?.map((booster) => (
                <div key={booster.booster_id} className="bg-wow-accent rounded-lg p-4">
                  <div className="flex items-center justify-between mb-3">
                    <div className="flex items-center space-x-3">
                      {booster.booster_avatar && (
                        <img
                          src={booster.booster_avatar}
                          alt={booster.booster_name}
                          className="w-10 h-10 rounded-full"
                        />
                      )}
                      <div>
                        <div className="font-bold">{booster.booster_name}</div>
                        <div className="text-sm text-gray-400">{booster.order_count} orders</div>
                      </div>
                    </div>
                    {booster.total_unpaid > 0 && (
                      <button
                        onClick={() => setInitiatingPayment(booster)}
                        className="text-xs bg-green-600 hover:bg-green-700 px-3 py-1.5 rounded font-medium"
                      >
                        Pay Now
                      </button>
                    )}
                  </div>
                  <div className="space-y-1 text-sm">
                    <div className="flex justify-between">
                      <span className="text-gray-400">Total Earnings:</span>
                      <span className="text-wow-gold">{booster.total_earnings?.toLocaleString()}g</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-gray-400">Paid Out:</span>
                      <span className="text-green-400">{booster.total_paid?.toLocaleString()}g</span>
                    </div>
                    <div className="flex justify-between font-bold">
                      <span className="text-gray-400">Unpaid:</span>
                      <span className={booster.total_unpaid > 0 ? 'text-red-400' : 'text-green-400'}>
                        {booster.total_unpaid?.toLocaleString()}g
                      </span>
                    </div>
                  </div>
                </div>
              ))}
              {earningsData?.booster_totals?.length === 0 && (
                <div className="col-span-full text-center py-4 text-gray-400">
                  No booster earnings yet
                </div>
              )}
            </div>
          )}
        </div>

        {/* Order Earnings Detail */}
        <div className="card p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold mb-4">Order Earnings Detail</h2>
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="text-left text-gray-400 border-b border-gray-700">
                  <th className="pb-3 pr-4">Order</th>
                  <th className="pb-3 pr-4">Service</th>
                  <th className="pb-3 pr-4">Booster</th>
                  <th className="pb-3 pr-4">Status</th>
                  <th className="pb-3 pr-4">Payment</th>
                  <th className="pb-3 pr-4 text-right">Gold Paid</th>
                  <th className="pb-3 pr-4 text-right">Booster Cut (65%)</th>
                  <th className="pb-3 pr-4 text-right">Paid Out</th>
                  <th className="pb-3 pr-4 text-right">Unpaid</th>
                  <th className="pb-3">Actions</th>
                </tr>
              </thead>
              <tbody>
                {earningsData?.orders?.map((earning) => {
                  const orderEntries = orderGroups.get(earning.order_id) ?? []
                  const hasUnpaidInOrder = orderEntries.some((e) => e.payment_status === 'unpaid')
                  const isMultiBooster = earning.required_boosters > 1

                  return (
                    <tr key={`${earning.order_id}-${earning.booster_id}`} className="border-b border-gray-800">
                      <td className="py-3 pr-4">
                        <div className="font-mono text-sm">{earning.order_number}</div>
                        {isMultiBooster && (
                          <div className="text-xs text-gray-500 mt-0.5">
                            {earning.required_boosters} boosters
                          </div>
                        )}
                      </td>
                      <td className="py-3 pr-4">{earning.service_name}</td>
                      <td className="py-3 pr-4">
                        <div className="flex items-center space-x-2">
                          {earning.booster_avatar && (
                            <img
                              src={earning.booster_avatar}
                              alt={earning.booster_name}
                              className="w-6 h-6 rounded-full"
                            />
                          )}
                          <span>{earning.booster_name}</span>
                        </div>
                      </td>
                      <td className="py-3 pr-4">
                        <span className={`px-2 py-1 rounded text-xs ${
                          earning.status === 'completed' ? 'bg-wow-gold/20 text-wow-gold' :
                          earning.status === 'in_progress' ? 'bg-blue-400/20 text-blue-400' :
                          'bg-gray-600/20 text-gray-400'
                        }`}>
                          {earning.status.replace('_', ' ')}
                        </span>
                      </td>
                      <td className="py-3 pr-4">
                        <span className={`px-2 py-1 rounded text-xs font-medium ${
                          earning.payment_status === 'paid'
                            ? 'bg-green-500/20 text-green-400'
                            : 'bg-red-500/20 text-red-400'
                        }`}>
                          {earning.payment_status === 'paid' ? 'Paid' : 'Unpaid'}
                        </span>
                      </td>
                      <td className="py-3 pr-4 text-right">{earning.gold_paid?.toLocaleString()}g</td>
                      <td className="py-3 pr-4 text-right text-wow-gold">
                        {earning.booster_earnings?.toLocaleString()}g
                      </td>
                      <td className="py-3 pr-4 text-right text-green-400">{earning.paid_out?.toLocaleString()}g</td>
                      <td className={`py-3 pr-4 text-right font-bold ${earning.unpaid > 0 ? 'text-red-400' : 'text-green-400'}`}>
                        {earning.unpaid?.toLocaleString()}g
                      </td>
                      <td className="py-3">
                        <div className="flex flex-col gap-1">
                          {/* Per-booster Mark Paid / Mark Unpaid */}
                          {earning.order_booster_id && earning.payment_status === 'unpaid' && (
                            <button
                              onClick={() => markBoosterPaidMutation.mutate({
                                orderBoosterId: earning.order_booster_id!,
                                status: 'paid',
                              })}
                              disabled={markBoosterPaidMutation.isPending}
                              className="text-xs bg-green-600 hover:bg-green-700 px-2 py-1 rounded disabled:opacity-50"
                            >
                              Mark Paid
                            </button>
                          )}
                          {earning.order_booster_id && earning.payment_status === 'paid' && (
                            <button
                              onClick={() => markBoosterPaidMutation.mutate({
                                orderBoosterId: earning.order_booster_id!,
                                status: 'unpaid',
                              })}
                              disabled={markBoosterPaidMutation.isPending}
                              className="text-xs bg-yellow-600 hover:bg-yellow-700 px-2 py-1 rounded disabled:opacity-50"
                            >
                              Mark Unpaid
                            </button>
                          )}
                          {/* Pay All for multi-booster orders with unpaid entries */}
                          {isMultiBooster && hasUnpaidInOrder && earning.order_booster_id && (
                            <button
                              onClick={() => payAllBoostersMutation.mutate(earning.order_id)}
                              disabled={payAllBoostersMutation.isPending}
                              className="text-xs bg-blue-600 hover:bg-blue-700 px-2 py-1 rounded disabled:opacity-50"
                            >
                              Pay All
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })}
                {earningsData?.orders?.length === 0 && (
                  <tr>
                    <td colSpan={10} className="py-8 text-center text-gray-400">
                      No booster earnings yet
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Payment History */}
        <div className="card p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold mb-4">Payment History (Last 20)</h2>
          {paymentsLoading ? (
            <div className="text-center py-4 text-gray-400">Loading...</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="text-left text-gray-400 border-b border-gray-700">
                    <th className="pb-3 pr-4">Booster</th>
                    <th className="pb-3 pr-4">Amount</th>
                    <th className="pb-3 pr-4">Status</th>
                    <th className="pb-3 pr-4">Initiated</th>
                    <th className="pb-3 pr-4">Confirmed</th>
                    <th className="pb-3">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {boosterPaymentsData?.data?.payments?.slice(0, 20).map((payment: any) => (
                    <tr key={payment.id} className="border-b border-gray-800">
                      <td className="py-3 pr-4">{payment.booster_name}</td>
                      <td className="py-3 pr-4 text-wow-gold font-bold">{payment.amount?.toLocaleString()}g</td>
                      <td className="py-3 pr-4">
                        <span className={`px-2 py-1 rounded text-xs ${
                          payment.status === 'confirmed' ? 'bg-green-500/20 text-green-400' :
                          payment.status === 'awaiting_confirmation' ? 'bg-yellow-500/20 text-yellow-400' :
                          payment.status === 'pending' ? 'bg-blue-500/20 text-blue-400' :
                          payment.status === 'expired' ? 'bg-red-500/20 text-red-400' :
                          'bg-gray-500/20 text-gray-400'
                        }`}>
                          {payment.status === 'awaiting_confirmation' ? 'Awaiting Booster' : payment.status}
                        </span>
                      </td>
                      <td className="py-3 pr-4 text-sm text-gray-400">
                        {new Date(payment.created_at).toLocaleDateString()}
                      </td>
                      <td className="py-3 pr-4 text-sm">
                        {payment.confirmed_at ? (
                          <span className="text-green-400">{new Date(payment.confirmed_at).toLocaleDateString()}</span>
                        ) : (
                          <span className="text-gray-500">-</span>
                        )}
                      </td>
                      <td className="py-3">
                        {(payment.status === 'pending' || payment.status === 'awaiting_confirmation') && (
                          <button
                            onClick={() => cancelPaymentMutation.mutate(payment.id)}
                            className="text-xs bg-red-600 hover:bg-red-700 px-2 py-1 rounded"
                          >
                            Cancel
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {(!boosterPaymentsData?.data?.payments || boosterPaymentsData.data.payments.length === 0) && (
                    <tr>
                      <td colSpan={6} className="py-8 text-center text-gray-400">
                        No payments yet
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Payment Code Modal */}
      {initiatingPayment && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-wow-card rounded-lg p-6 max-w-md w-full">
            <h2 className="text-xl font-bold mb-4">Pay Booster</h2>

            {!generatedPaymentCode ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  const formData = new FormData(e.target as HTMLFormElement)
                  initiatePaymentMutation.mutate({
                    booster_id: initiatingPayment.booster_id,
                    amount: parseInt(formData.get('amount') as string),
                    notes: formData.get('notes') as string || undefined,
                    order_ids: initiatingPayment.unpaid_order_ids || [],
                  })
                }}
              >
                <div className="mb-4 space-y-2">
                  <p className="text-gray-400">
                    Booster: <span className="text-blue-400 font-bold">{initiatingPayment.booster_name}</span>
                  </p>
                  <p className="text-gray-400">
                    Unpaid Balance: <span className="text-red-400 font-bold">{initiatingPayment.total_unpaid?.toLocaleString()}g</span>
                  </p>
                </div>

                <div className="mb-4">
                  <label className="block text-sm text-gray-400 mb-1">Amount to Pay</label>
                  <input
                    type="number"
                    name="amount"
                    defaultValue={initiatingPayment.total_unpaid}
                    className="w-full bg-wow-accent border border-gray-600 rounded px-3 py-2"
                    required
                  />
                </div>

                <div className="mb-4">
                  <label className="block text-sm text-gray-400 mb-1">Notes (optional)</label>
                  <input
                    type="text"
                    name="notes"
                    placeholder="e.g., Weekly payout"
                    className="w-full bg-wow-accent border border-gray-600 rounded px-3 py-2"
                  />
                </div>

                <div className="flex space-x-3">
                  <button
                    type="button"
                    onClick={() => setInitiatingPayment(null)}
                    className="flex-1 bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={initiatePaymentMutation.isPending}
                    className="flex-1 bg-green-600 hover:bg-green-700 px-4 py-2 rounded disabled:opacity-50"
                  >
                    {initiatePaymentMutation.isPending ? 'Generating...' : 'Generate Code'}
                  </button>
                </div>
              </form>
            ) : (
              <div>
                <div className="mb-4 p-4 bg-wow-accent rounded-lg text-center">
                  <p className="text-sm text-gray-400 mb-2">Payment Code</p>
                  <div className="flex items-center justify-center space-x-2">
                    <span className="text-3xl font-mono font-bold text-wow-gold tracking-wider">
                      {generatedPaymentCode}
                    </span>
                    <button
                      onClick={() => {
                        navigator.clipboard.writeText(generatedPaymentCode)
                        setPaymentCodeCopied(true)
                        setTimeout(() => setPaymentCodeCopied(false), 2000)
                      }}
                      className="p-2 hover:bg-gray-600 rounded"
                      title="Copy to clipboard"
                    >
                      {paymentCodeCopied ? (
                        <span className="text-green-400 text-sm">Copied!</span>
                      ) : (
                        <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
                        </svg>
                      )}
                    </button>
                  </div>
                </div>

                <div className="mb-4 p-4 bg-blue-900/30 border border-blue-500/30 rounded-lg">
                  <h3 className="font-bold text-blue-400 mb-2">Instructions:</h3>
                  <ol className="text-sm text-gray-300 space-y-1 list-decimal list-inside">
                    <li>Trade the gold to the booster in-game</li>
                    <li>Share this code with them (whisper or trade note)</li>
                    <li>Booster enters the code on their dashboard or Discord</li>
                    <li>Payment is marked complete when they confirm</li>
                  </ol>
                </div>

                <div className="flex space-x-3">
                  <button
                    onClick={() => {
                      setInitiatingPayment(null)
                      setGeneratedPaymentCode(null)
                    }}
                    className="flex-1 bg-gray-600 hover:bg-gray-700 px-4 py-2 rounded"
                  >
                    Close
                  </button>
                  <button
                    onClick={() => {
                      const paymentId = initiatePaymentMutation.data?.data?.id
                      if (paymentId) {
                        markPaymentSentMutation.mutate(paymentId)
                      }
                    }}
                    disabled={markPaymentSentMutation.isPending}
                    className="flex-1 bg-green-600 hover:bg-green-700 px-4 py-2 rounded disabled:opacity-50"
                  >
                    {markPaymentSentMutation.isPending ? 'Saving...' : 'Payment Sent'}
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Booster Payout Modal (Legacy) */}
      {payoutOrder && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-wow-card rounded-lg p-6 max-w-md w-full">
            <h2 className="text-xl font-bold mb-4">Pay Booster</h2>
            <div className="mb-4 space-y-2">
              <p className="text-gray-400">
                Order: <span className="text-white font-mono">{payoutOrder.order_number}</span>
              </p>
              <p className="text-gray-400">
                Booster: <span className="text-blue-400">{payoutOrder.booster_name}</span>
              </p>
              <p className="text-gray-400">
                Total Earnings: <span className="text-wow-gold">{payoutOrder.booster_earnings?.toLocaleString()}g</span>
              </p>
              <p className="text-gray-400">
                Already Paid: <span className="text-green-400">{payoutOrder.paid_out?.toLocaleString()}g</span>
              </p>
              <p className="text-gray-400">
                Unpaid: <span className="text-red-400 font-bold">{payoutOrder.unpaid?.toLocaleString()}g</span>
              </p>
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const form = e.target as HTMLFormElement
                const formData = new FormData(form)
                recordPayoutMutation.mutate({
                  order_id: payoutOrder.order_id,
                  gold_amount: parseInt(formData.get('amount') as string),
                  character_received: formData.get('character') as string,
                  realm_received: formData.get('realm') as string,
                  notes: `Payout to ${payoutOrder.booster_name} for order ${payoutOrder.order_number}`,
                })
              }}
              className="space-y-4"
            >
              <div>
                <label className="block text-sm mb-1">Gold Amount to Pay</label>
                <input
                  type="number"
                  name="amount"
                  defaultValue={payoutOrder.unpaid}
                  className="input"
                  required
                />
              </div>
              <div>
                <label className="block text-sm mb-1">Booster's Character (receiving gold)</label>
                <input type="text" name="character" className="input" required placeholder="CharacterName" />
              </div>
              <div>
                <label className="block text-sm mb-1">Realm</label>
                <input type="text" name="realm" className="input" required placeholder="Realm" />
              </div>
              <div className="flex space-x-3">
                <button type="button" onClick={() => setPayoutOrder(null)} className="btn-secondary flex-1">
                  Cancel
                </button>
                <button
                  type="submit"
                  className="btn-primary flex-1"
                  disabled={recordPayoutMutation.isPending}
                >
                  {recordPayoutMutation.isPending ? 'Processing...' : 'Confirm Payout'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </>
  )
}
