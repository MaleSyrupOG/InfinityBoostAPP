import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { adminApi, advertiserPaymentsApi, AdvertiserPayment } from '../../../services/api'

export default function AdvertiserPaysTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const [initiatingAdvertiserPayment, setInitiatingAdvertiserPayment] = useState<any>(null)
  const [generatedAdvertiserPaymentCode, setGeneratedAdvertiserPaymentCode] = useState<string | null>(null)

  const { data: advertiserEarningsData, isLoading: advertiserEarningsLoading } = useQuery({
    queryKey: ['admin-advertiser-earnings'],
    queryFn: () => adminApi.getAdvertiserEarnings(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: advertiserPaymentsData, isLoading: advertiserPaymentsLoading } = useQuery({
    queryKey: ['admin-advertiser-payments'],
    queryFn: () => advertiserPaymentsApi.list({ page_size: 50 }),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const initiateAdvertiserPaymentMutation = useMutation({
    mutationFn: (data: { advertiser_id: string; amount: number; notes?: string; order_ids?: string[] }) =>
      advertiserPaymentsApi.initiate(data),
    onSuccess: (response) => {
      setGeneratedAdvertiserPaymentCode(response.data.payment_code)
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-payments'] })
    },
    onError: (error: any) => {
      console.error('Failed to initiate advertiser payment:', error)
      alert(`Failed to initiate payment: ${error.response?.data?.detail || error.message}`)
    },
  })

  const markAdvertiserPaymentSentMutation = useMutation({
    mutationFn: (paymentId: string) => advertiserPaymentsApi.markSent(paymentId),
    onSuccess: () => {
      setInitiatingAdvertiserPayment(null)
      setGeneratedAdvertiserPaymentCode(null)
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-payments'] })
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-earnings'] })
    },
    onError: (error: any) => {
      console.error('Failed to mark advertiser payment as sent:', error)
      alert(`Failed to mark as sent: ${error.response?.data?.detail || error.message}`)
    },
  })

  const cancelAdvertiserPaymentMutation = useMutation({
    mutationFn: (paymentId: string) => advertiserPaymentsApi.cancel(paymentId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-advertiser-payments'] })
    },
  })

  return (
    <>
      <div className="space-y-4 sm:space-y-6">
        {/* Unpaid Advertiser Earnings */}
        <div className="card p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold mb-4">Unpaid Advertiser Earnings (30% cut)</h2>
          {advertiserEarningsLoading ? (
            <div className="text-center py-4 text-gray-400">Loading...</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="text-left text-gray-400 border-b border-gray-700">
                    <th className="pb-3 pr-4">Advertiser</th>
                    <th className="pb-3 pr-4">Completed Orders</th>
                    <th className="pb-3 pr-4">Total Earned</th>
                    <th className="pb-3 pr-4">Already Paid</th>
                    <th className="pb-3 pr-4">Unpaid</th>
                    <th className="pb-3">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {advertiserEarningsData?.data?.advertisers?.map((advertiser: any) => (
                    <tr key={advertiser.id} className="border-b border-gray-800">
                      <td className="py-3 pr-4">{advertiser.discord_username}</td>
                      <td className="py-3 pr-4">{advertiser.completed_orders}</td>
                      <td className="py-3 pr-4 text-wow-gold">{advertiser.total_earnings?.toLocaleString()}g</td>
                      <td className="py-3 pr-4 text-green-400">{advertiser.total_paid?.toLocaleString()}g</td>
                      <td className="py-3 pr-4 text-yellow-400 font-bold">{advertiser.unpaid?.toLocaleString()}g</td>
                      <td className="py-3">
                        {advertiser.unpaid > 0 && (
                          <button
                            onClick={() => setInitiatingAdvertiserPayment(advertiser)}
                            className="btn btn-primary text-sm"
                          >
                            Pay
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {(!advertiserEarningsData?.data?.advertisers || advertiserEarningsData?.data?.advertisers?.length === 0) && (
                    <tr>
                      <td colSpan={6} className="py-8 text-center text-gray-400">
                        No advertiser earnings yet
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Payment History */}
        <div className="card p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold mb-4">Advertiser Payment History (Last 20)</h2>
          {advertiserPaymentsLoading ? (
            <div className="text-center py-4 text-gray-400">Loading...</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="text-left text-gray-400 border-b border-gray-700">
                    <th className="pb-3 pr-4">Advertiser</th>
                    <th className="pb-3 pr-4">Amount</th>
                    <th className="pb-3 pr-4">Status</th>
                    <th className="pb-3 pr-4">Initiated</th>
                    <th className="pb-3 pr-4">Confirmed</th>
                    <th className="pb-3">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {advertiserPaymentsData?.data?.payments?.slice(0, 20).map((payment: AdvertiserPayment) => (
                    <tr key={payment.id} className="border-b border-gray-800">
                      <td className="py-3 pr-4">{(payment as any).advertiser_name || 'Unknown'}</td>
                      <td className="py-3 pr-4 text-wow-gold font-bold">{payment.amount?.toLocaleString()}g</td>
                      <td className="py-3 pr-4">
                        <span className={`px-2 py-1 rounded text-xs ${
                          payment.status === 'confirmed' ? 'bg-green-500/20 text-green-400' :
                          payment.status === 'awaiting_confirmation' ? 'bg-yellow-500/20 text-yellow-400' :
                          payment.status === 'pending' ? 'bg-blue-500/20 text-blue-400' :
                          payment.status === 'expired' ? 'bg-red-500/20 text-red-400' :
                          'bg-gray-500/20 text-gray-400'
                        }`}>
                          {payment.status === 'awaiting_confirmation' ? 'Awaiting Advertiser' : payment.status}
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
                            onClick={() => cancelAdvertiserPaymentMutation.mutate(payment.id)}
                            className="text-xs bg-red-600 hover:bg-red-700 px-2 py-1 rounded"
                          >
                            Cancel
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {(!advertiserPaymentsData?.data?.payments || advertiserPaymentsData?.data?.payments?.length === 0) && (
                    <tr>
                      <td colSpan={6} className="py-8 text-center text-gray-400">
                        No advertiser payments yet
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Initiate Advertiser Payment Modal */}
      {initiatingAdvertiserPayment && (
        <div className="fixed inset-0 bg-black/80 flex items-center justify-center z-50 p-4">
          <div className="card p-6 max-w-md w-full max-h-[90vh] overflow-y-auto">
            <h3 className="text-xl font-bold mb-4">Pay Advertiser: {initiatingAdvertiserPayment.discord_username}</h3>

            {!generatedAdvertiserPaymentCode ? (
              <form onSubmit={(e) => {
                e.preventDefault()
                const form = e.target as HTMLFormElement
                const amount = parseInt((form.elements.namedItem('amount') as HTMLInputElement).value)
                initiateAdvertiserPaymentMutation.mutate({
                  advertiser_id: initiatingAdvertiserPayment.id,
                  amount,
                  notes: `Payment to ${initiatingAdvertiserPayment.discord_username}`,
                })
              }}>
                <div className="space-y-4">
                  <div>
                    <label className="block text-sm text-gray-400 mb-2">Unpaid Amount</label>
                    <div className="text-2xl font-bold text-wow-gold">{initiatingAdvertiserPayment.unpaid?.toLocaleString()}g</div>
                  </div>
                  <div>
                    <label className="block text-sm text-gray-400 mb-2">Amount to Pay</label>
                    <input
                      type="number"
                      name="amount"
                      defaultValue={initiatingAdvertiserPayment.unpaid}
                      max={initiatingAdvertiserPayment.unpaid}
                      min={1}
                      className="input w-full"
                      required
                    />
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="submit"
                      className="btn btn-primary flex-1"
                      disabled={initiateAdvertiserPaymentMutation.isPending}
                    >
                      {initiateAdvertiserPaymentMutation.isPending ? 'Generating...' : 'Generate Code'}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setInitiatingAdvertiserPayment(null)
                        setGeneratedAdvertiserPaymentCode(null)
                      }}
                      className="btn flex-1"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              </form>
            ) : (
              <div className="space-y-4">
                <div className="bg-wow-accent p-4 rounded text-center">
                  <div className="text-sm text-gray-400 mb-2">Payment Code for Advertiser</div>
                  <div className="text-3xl font-bold text-wow-gold tracking-wider">{generatedAdvertiserPaymentCode}</div>
                  <div className="text-sm text-gray-400 mt-2">
                    Send this code to the advertiser after completing the gold trade
                  </div>
                </div>
                <div className="text-sm text-gray-400">
                  <p>1. Trade the gold to the advertiser in-game</p>
                  <p>2. Tell them to confirm with: <code className="bg-wow-accent px-1 rounded">/confirm-payment {generatedAdvertiserPaymentCode}</code></p>
                  <p>3. Or confirm on the Advertiser Dashboard</p>
                </div>
                <div className="flex gap-2">
                  <button
                    onClick={() => {
                      const paymentId = initiateAdvertiserPaymentMutation.data?.data?.id
                      if (paymentId) {
                        markAdvertiserPaymentSentMutation.mutate(paymentId)
                      }
                    }}
                    className="btn btn-primary flex-1"
                    disabled={markAdvertiserPaymentSentMutation.isPending}
                  >
                    {markAdvertiserPaymentSentMutation.isPending ? 'Marking...' : 'Mark as Sent'}
                  </button>
                  <button
                    onClick={() => {
                      setInitiatingAdvertiserPayment(null)
                      setGeneratedAdvertiserPaymentCode(null)
                    }}
                    className="btn flex-1"
                  >
                    Close
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </>
  )
}
