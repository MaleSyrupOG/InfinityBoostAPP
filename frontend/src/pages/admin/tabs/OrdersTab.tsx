import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { ordersApi, adminApi, operationsApi, Order, User } from '../../../services/api'
import GroupComposition from '../../../components/GroupComposition'

const statusConfig: Record<string, { label: string; color: string; bg: string }> = {
  pending: { label: 'Pending', color: 'text-yellow-400', bg: 'bg-yellow-400/20' },
  confirmed: { label: 'Confirmed', color: 'text-green-400', bg: 'bg-green-400/20' },
  rolling: { label: 'Rolling', color: 'text-purple-400', bg: 'bg-purple-400/20' },
  in_progress: { label: 'In Progress', color: 'text-blue-400', bg: 'bg-blue-400/20' },
  completed: { label: 'Completed', color: 'text-wow-gold', bg: 'bg-wow-gold/20' },
  cancelled: { label: 'Cancelled', color: 'text-red-400', bg: 'bg-red-400/20' },
}

const assemblyStatusConfig: Record<string, { label: string; color: string; bg: string }> = {
  assembling: { label: 'Assembling', color: 'text-yellow-400', bg: 'bg-yellow-400/20' },
  ready: { label: 'Ready', color: 'text-blue-400', bg: 'bg-blue-400/20' },
  in_progress: { label: 'In Progress', color: 'text-green-400', bg: 'bg-green-400/20' },
  completed: { label: 'Completed', color: 'text-gray-400', bg: 'bg-gray-400/20' },
}

const isCustomOrder = (order: Order) => order.total_gold === 0
const formatGold = (amount: number) => amount.toLocaleString()
const formatOrderPrice = (order: Order) => {
  if (isCustomOrder(order)) return 'Price TBD'
  return `${formatGold(order.total_gold)}g`
}

function isMultiBoosterOrder(order: Order): boolean {
  return (order.required_boosters ?? 1) > 1
}

function getFilledBoosterCount(order: Order): number {
  if (!order.order_boosters) return 0
  return order.order_boosters.filter(
    (b) => b.status.toLowerCase() !== 'declined'
  ).length
}

export default function OrdersTab() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const [statusFilter, setStatusFilter] = useState<string>('')
  const [selectedOrder, setSelectedOrder] = useState<Order | null>(null)
  const [assigningOrder, setAssigningOrder] = useState<Order | null>(null)
  const [expandedOrderId, setExpandedOrderId] = useState<string | null>(null)

  const { data: ordersData, isLoading: ordersLoading } = useQuery({
    queryKey: ['admin-orders', statusFilter],
    queryFn: () => ordersApi.list({ status: statusFilter || undefined, page_size: 100 }),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: boostersData } = useQuery({
    queryKey: ['admin-boosters'],
    queryFn: () => adminApi.listBoosters(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: recommendationsData, isLoading: recommendationsLoading } = useQuery({
    queryKey: ['booster-recommendations', assigningOrder?.id],
    queryFn: () => operationsApi.getBoosterRecommendations(assigningOrder!.id),
    enabled: !!assigningOrder,
  })

  const updateOrderMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: { status?: string } }) =>
      ordersApi.update(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
      queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
    },
  })

  const completeOrderMutation = useMutation({
    mutationFn: (id: string) => ordersApi.complete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
      queryClient.invalidateQueries({ queryKey: ['admin-stats'] })
    },
  })

  const recordPaymentMutation = useMutation({
    mutationFn: (data: { order_id: string; gold_amount: number; character_received: string; realm_received: string; total_gold?: number }) =>
      adminApi.recordTransaction({
        ...data,
        type: 'payment',
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
      setSelectedOrder(null)
    },
  })

  const assignBoosterMutation = useMutation({
    mutationFn: ({ orderId, boosterId }: { orderId: string; boosterId: string }) =>
      adminApi.assignBooster(orderId, boosterId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
      setAssigningOrder(null)
    },
  })

  const orders: Order[] = ordersData?.data?.orders || []
  const boosters: User[] = boostersData?.data || []
  const boosterMap = new Map(boosters.map(b => [b.id, b]))

  return (
    <>
      <div className="card p-4 sm:p-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
          <h2 className="text-lg sm:text-xl font-bold">Orders</h2>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="select w-full sm:w-40"
          >
            <option value="">All Status</option>
            <option value="pending">Pending</option>
            <option value="confirmed">Confirmed</option>
            <option value="in_progress">In Progress</option>
            <option value="completed">Completed</option>
            <option value="cancelled">Cancelled</option>
          </select>
        </div>

        {ordersLoading ? (
          <div className="text-center py-8 text-gray-400">Loading...</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="text-left text-gray-400 border-b border-gray-700">
                  <th className="pb-3 pr-4">Order</th>
                  <th className="pb-3 pr-4">Customer</th>
                  <th className="pb-3 pr-4">Character</th>
                  <th className="pb-3 pr-4">Status</th>
                  <th className="pb-3 pr-4">Booster</th>
                  <th className="pb-3 pr-4">Total/Paid</th>
                  <th className="pb-3">Actions</th>
                </tr>
              </thead>
              <tbody>
                {orders.map((order) => {
                  const multiBooster = isMultiBoosterOrder(order)
                  const isExpanded = expandedOrderId === order.id
                  const filledCount = getFilledBoosterCount(order)
                  const assemblyStyle = order.assembly_status
                    ? assemblyStatusConfig[order.assembly_status]
                    : null

                  return (
                    <tr key={order.id} className="border-b border-gray-800">
                      <td className="py-4 pr-4 font-mono align-top">{order.order_number}</td>
                      <td className="py-4 pr-4 align-top">
                        <div className="flex items-center space-x-2">
                          {order.customer_discord_avatar && (
                            <img
                              src={order.customer_discord_avatar}
                              alt=""
                              className="w-6 h-6 rounded-full"
                            />
                          )}
                          <span>{order.customer_discord_username || 'Unknown'}</span>
                        </div>
                      </td>
                      <td className="py-4 pr-4 align-top">
                        {order.character_name}-{order.character_realm}
                      </td>
                      <td className="py-4 pr-4 align-top">
                        <div className="flex flex-col gap-1.5">
                          <span className={`px-2 py-1 rounded text-sm inline-block w-fit ${statusConfig[order.status]?.bg || 'bg-gray-400/20'} ${statusConfig[order.status]?.color || 'text-gray-400'}`}>
                            {statusConfig[order.status]?.label || order.status}
                          </span>
                          {assemblyStyle && (
                            <span className={`px-2 py-0.5 rounded text-xs inline-block w-fit ${assemblyStyle.bg} ${assemblyStyle.color}`}>
                              {assemblyStyle.label}
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="py-4 pr-4 align-top">
                        {multiBooster ? (
                          <div>
                            <button
                              onClick={() => setExpandedOrderId(isExpanded ? null : order.id)}
                              className="flex items-center gap-1.5 text-sm hover:text-blue-400 transition-colors"
                            >
                              <span className="px-2 py-0.5 rounded text-xs bg-purple-500/20 text-purple-400 font-medium">
                                {filledCount}/{order.required_boosters} boosters
                              </span>
                              <svg
                                className={`w-3.5 h-3.5 text-gray-400 transition-transform ${isExpanded ? 'rotate-180' : ''}`}
                                fill="none"
                                viewBox="0 0 24 24"
                                stroke="currentColor"
                                strokeWidth={2}
                              >
                                <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
                              </svg>
                            </button>
                            {isExpanded && (
                              <div className="mt-3">
                                <GroupComposition
                                  orderBoosters={order.order_boosters || []}
                                  requiredBoosters={order.required_boosters || 1}
                                  assemblyStatus={order.assembly_status}
                                  showPayouts={true}
                                />
                              </div>
                            )}
                          </div>
                        ) : order.booster_id ? (
                          <div className="flex items-center space-x-2">
                            {boosterMap.get(order.booster_id)?.discord_avatar && (
                              <img
                                src={boosterMap.get(order.booster_id)?.discord_avatar || ''}
                                alt=""
                                className="w-6 h-6 rounded-full"
                              />
                            )}
                            <span className="text-blue-400">
                              {boosterMap.get(order.booster_id)?.discord_username || 'Unknown'}
                            </span>
                          </div>
                        ) : (
                          <span className="text-gray-500">Unassigned</span>
                        )}
                      </td>
                      <td className="py-4 pr-4 align-top">
                        <div className={isCustomOrder(order) ? 'text-purple-400' : 'text-wow-gold'}>
                          {formatOrderPrice(order)}
                        </div>
                        <div className="text-xs text-gray-400">
                          Paid: {formatGold(order.gold_paid)}g
                        </div>
                      </td>
                      <td className="py-4 align-top">
                        <div className="flex space-x-2">
                          {order.status === 'pending' && isCustomOrder(order) && (
                            <button
                              onClick={() => setSelectedOrder(order)}
                              className="text-xs bg-purple-600 hover:bg-purple-700 px-2 py-1 rounded"
                            >
                              Set Price
                            </button>
                          )}
                          {order.status === 'pending' && !isCustomOrder(order) && (
                            <button
                              onClick={() => setSelectedOrder(order)}
                              className="text-xs bg-green-600 hover:bg-green-700 px-2 py-1 rounded"
                            >
                              Confirm Pay
                            </button>
                          )}
                          {!order.booster_id && order.status !== 'cancelled' && order.status !== 'completed' && (
                            <button
                              onClick={() => setAssigningOrder(order)}
                              className="text-xs bg-blue-600 hover:bg-blue-700 px-2 py-1 rounded"
                            >
                              Assign
                            </button>
                          )}
                          {order.status === 'in_progress' && (
                            <button
                              onClick={() => completeOrderMutation.mutate(order.id)}
                              className="text-xs bg-wow-gold text-black px-2 py-1 rounded"
                            >
                              Complete
                            </button>
                          )}
                          {order.status !== 'cancelled' && order.status !== 'completed' && (
                            <button
                              onClick={() =>
                                updateOrderMutation.mutate({
                                  id: order.id,
                                  data: { status: 'cancelled' },
                                })
                              }
                              className="text-xs bg-red-600 hover:bg-red-700 px-2 py-1 rounded"
                            >
                              Cancel
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Payment Modal */}
      {selectedOrder && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-wow-card rounded-lg p-6 max-w-md w-full">
            <h2 className="text-xl font-bold mb-4">Confirm Payment</h2>
            <p className="text-gray-400 mb-4">
              Order: <span className="text-white">{selectedOrder.order_number}</span>
            </p>
            <p className="text-gray-400 mb-4">
              Current Total: <span className="text-wow-gold">{formatGold(selectedOrder.total_gold)}g</span> |
              Paid: <span className="text-green-400">{formatGold(selectedOrder.gold_paid)}g</span> |
              Remaining: <span className="text-yellow-400">{formatGold(selectedOrder.total_gold - selectedOrder.gold_paid)}g</span>
            </p>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const form = e.target as HTMLFormElement
                const formData = new FormData(form)
                const totalGoldValue = formData.get('total_gold') as string
                const data: { order_id: string; gold_amount: number; character_received: string; realm_received: string; total_gold?: number } = {
                  order_id: selectedOrder.id,
                  gold_amount: parseInt(formData.get('amount') as string),
                  character_received: formData.get('character') as string,
                  realm_received: formData.get('realm') as string,
                }
                if (totalGoldValue && parseInt(totalGoldValue) !== selectedOrder.total_gold) {
                  data.total_gold = parseInt(totalGoldValue)
                }
                recordPaymentMutation.mutate(data)
              }}
              className="space-y-4"
            >
              <div>
                <label className="block text-sm mb-1">Total Gold for Order (negotiated price)</label>
                <input
                  type="number"
                  name="total_gold"
                  defaultValue={selectedOrder.total_gold}
                  className="input"
                  placeholder="Leave as-is or enter new total"
                />
                <p className="text-xs text-gray-500 mt-1">Change this if the final price differs from the original (affects booster 65% cut)</p>
              </div>
              <div>
                <label className="block text-sm mb-1">Gold Amount Received Now</label>
                <input
                  type="number"
                  name="amount"
                  defaultValue={selectedOrder.total_gold - selectedOrder.gold_paid}
                  className="input"
                  required
                />
              </div>
              <div>
                <label className="block text-sm mb-1">Character Received</label>
                <input type="text" name="character" className="input" required placeholder="CharacterName" />
              </div>
              <div>
                <label className="block text-sm mb-1">Realm</label>
                <input type="text" name="realm" className="input" required placeholder="Realm" />
              </div>
              <div className="flex space-x-3">
                <button type="button" onClick={() => setSelectedOrder(null)} className="btn-secondary flex-1">
                  Cancel
                </button>
                <button type="submit" className="btn-primary flex-1">
                  Confirm
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Assign Booster Modal */}
      {assigningOrder && (
        <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
          <div className="card p-6 max-w-2xl w-full max-h-[90vh] overflow-y-auto">
            <div className="flex justify-between items-start mb-4">
              <div>
                <h2 className="text-xl font-bold">Assign Booster</h2>
                <p className="text-sm text-gray-400">
                  Order: {assigningOrder.order_number} &bull; {assigningOrder.character_name}-{assigningOrder.character_realm}
                </p>
              </div>
              <button onClick={() => setAssigningOrder(null)} className="text-gray-400 hover:text-white">
                <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>

            {/* Recommendations Info */}
            {recommendationsData?.data && (
              <div className="bg-midnight-deep rounded-lg p-3 mb-4 text-sm">
                <p className="text-gray-400">
                  Service: <span className="text-white">{recommendationsData.data.service_name || 'Unknown'}</span>
                  {recommendationsData.data.service_category && (
                    <span className="ml-2 text-xs px-2 py-0.5 bg-gray-700 rounded">{recommendationsData.data.service_category}</span>
                  )}
                </p>
                <p className="text-gray-400">
                  Available boosters: <span className="text-green-400">{recommendationsData.data.total_available}</span>
                </p>
              </div>
            )}

            {/* Recommendations List */}
            {recommendationsLoading ? (
              <div className="text-center py-8 text-gray-400">Loading recommendations...</div>
            ) : recommendationsData?.data?.recommendations.length === 0 ? (
              <div className="text-center py-8 text-gray-400">No boosters available</div>
            ) : (
              <div className="space-y-2">
                <div className="text-sm text-gray-400 mb-3">
                  Boosters ranked by score (specialty, rating, workload, availability, response time)
                </div>
                {recommendationsData?.data?.recommendations.map((rec, index) => (
                  <div
                    key={rec.booster_id}
                    className={`flex items-center justify-between p-3 rounded-lg transition-colors ${
                      rec.flags.top_choice
                        ? 'bg-green-500/10 border border-green-500/30'
                        : rec.is_eligible
                        ? 'bg-wow-accent hover:bg-wow-accent/80'
                        : 'bg-gray-800/50 opacity-60'
                    }`}
                  >
                    <div className="flex items-center space-x-3">
                      <div className="text-lg font-bold text-gray-500 w-6">#{index + 1}</div>
                      {rec.booster_avatar ? (
                        <img src={rec.booster_avatar} alt="" className="w-10 h-10 rounded-full" />
                      ) : (
                        <div className="w-10 h-10 rounded-full bg-gray-700 flex items-center justify-center">
                          <span className="text-gray-400">{rec.booster_name?.[0]?.toUpperCase()}</span>
                        </div>
                      )}
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-semibold">{rec.booster_name}</span>
                          {rec.flags.top_choice && (
                            <span className="text-xs px-2 py-0.5 bg-green-500/20 text-green-400 rounded">Top Choice</span>
                          )}
                          {rec.flags.recommended && !rec.flags.top_choice && (
                            <span className="text-xs px-2 py-0.5 bg-blue-500/20 text-blue-400 rounded">Recommended</span>
                          )}
                          {rec.has_specialty && (
                            <span className="text-xs px-2 py-0.5 bg-purple-500/20 text-purple-400 rounded">Specialty</span>
                          )}
                        </div>
                        <div className="flex items-center gap-3 text-xs text-gray-400 mt-1">
                          <span>Score: <span className="text-white">{rec.score}</span></span>
                          <span>Rating: <span className="text-yellow-400">{rec.rating ? rec.rating.toFixed(1) : 'N/A'}</span></span>
                          <span>Orders: <span className={rec.flags.capacity_warning ? 'text-orange-400' : 'text-white'}>{rec.current_orders}/{rec.max_concurrent}</span></span>
                          {rec.is_on_shift && <span className="text-green-400">On Shift</span>}
                        </div>
                        {!rec.is_eligible && (
                          <div className="text-xs text-red-400 mt-1">
                            {rec.at_capacity && 'At capacity'}
                            {rec.below_min_rating && 'Below minimum rating'}
                          </div>
                        )}
                      </div>
                    </div>
                    <button
                      onClick={() => assignBoosterMutation.mutate({ orderId: assigningOrder.id, boosterId: rec.booster_id })}
                      disabled={!rec.is_eligible || assignBoosterMutation.isPending}
                      className={`px-4 py-2 rounded text-sm font-semibold transition-colors ${
                        rec.is_eligible
                          ? 'bg-blue-600 hover:bg-blue-700 text-white'
                          : 'bg-gray-700 text-gray-500 cursor-not-allowed'
                      }`}
                    >
                      {assignBoosterMutation.isPending ? 'Assigning...' : 'Assign'}
                    </button>
                  </div>
                ))}
              </div>
            )}

            <div className="flex justify-end mt-6">
              <button onClick={() => setAssigningOrder(null)} className="btn-secondary">
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
