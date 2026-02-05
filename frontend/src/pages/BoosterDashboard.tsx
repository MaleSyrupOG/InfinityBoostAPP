import { useState, useRef, useEffect } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../context/AuthContext'
import { ordersApi, customerExperienceApi, boosterPaymentsApi, Order, OrderBooster, LiveTracking } from '../services/api'
import GroupComposition from '../components/GroupComposition'

const BOOST_STEPS = [
  { value: 'waiting', label: 'Waiting to Start', icon: '⏳', description: 'Order received, preparing to begin' },
  { value: 'preparing', label: 'Preparing', icon: '⚙️', description: 'Getting character/account ready' },
  { value: 'in_progress', label: 'In Progress', icon: '🎮', description: 'Actively working on the boost' },
  { value: 'final_stage', label: 'Final Stage', icon: '🏁', description: 'Almost done, finishing up objectives' },
  { value: 'wrapping_up', label: 'Wrapping Up', icon: '✨', description: 'Final checks and cleanup' },
  { value: 'waiting_completion', label: 'Waiting for Completion', icon: '✅', description: 'Ready for admin to mark complete' },
  { value: 'completed', label: 'Completed', icon: '🏆', description: 'Boost finished successfully' },
]

export default function BoosterDashboard() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const [activeTab, setActiveTab] = useState<'my-orders' | 'rolling' | 'earnings'>('my-orders')
  const [selectedOrder, setSelectedOrder] = useState<Order | null>(null)
  const [paymentCode, setPaymentCode] = useState('')
  const fileInputRef = useRef<HTMLInputElement>(null)

  // Fetch booster's assigned orders (in_progress and completed)
  const { data: myOrdersInProgressData, isLoading: myOrdersInProgressLoading } = useQuery({
    queryKey: ['booster-orders', 'in_progress'],
    queryFn: () => ordersApi.list({ status: 'in_progress', my_orders: true }),
    enabled: isAuthenticated && (user?.role === 'booster' || user?.role === 'admin'),
  })

  const { data: myOrdersCompletedData, isLoading: myOrdersCompletedLoading } = useQuery({
    queryKey: ['booster-orders', 'completed'],
    queryFn: () => ordersApi.list({ status: 'completed', my_orders: true }),
    enabled: isAuthenticated && (user?.role === 'booster' || user?.role === 'admin'),
  })

  // Fetch orders in rolling state
  const { data: rollingOrdersData, isLoading: rollingLoading } = useQuery({
    queryKey: ['rolling-orders'],
    queryFn: () => ordersApi.getActiveRolls(),
    enabled: isAuthenticated && (user?.role === 'booster' || user?.role === 'admin'),
    refetchInterval: 5000, // Refresh every 5 seconds for live updates
  })



  // Fetch tracking for selected order
  const { data: trackingData } = useQuery({
    queryKey: ['tracking', selectedOrder?.id],
    queryFn: () => customerExperienceApi.getTracking(selectedOrder!.id),
    enabled: !!selectedOrder && selectedOrder.status === 'in_progress',
  })

  // Fetch screenshots for selected order
  const { data: screenshotsData, refetch: refetchScreenshots } = useQuery({
    queryKey: ['screenshots', selectedOrder?.id],
    queryFn: () => customerExperienceApi.getScreenshots(selectedOrder!.id),
    enabled: !!selectedOrder,
  })

  // Update tracking mutation
  const updateTrackingMutation = useMutation({
    mutationFn: ({ orderId, step }: { orderId: string; step: string }) =>
      customerExperienceApi.updateTracking(orderId, step),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['tracking', selectedOrder?.id] })
      queryClient.invalidateQueries({ queryKey: ['booster-orders'] })
    },
  })

  // Upload screenshot mutation
  const uploadScreenshotMutation = useMutation({
    mutationFn: ({ orderId, file, caption }: { orderId: string; file: File; caption?: string }) =>
      customerExperienceApi.uploadScreenshot(orderId, file, caption),
    onSuccess: () => {
      refetchScreenshots()
      if (fileInputRef.current) fileInputRef.current.value = ''
    },
  })

  // Fetch my payments (earnings)
  const { data: myPaymentsData, isLoading: paymentsLoading } = useQuery({
    queryKey: ['my-payments'],
    queryFn: () => boosterPaymentsApi.getMyPayments(),
    enabled: isAuthenticated && (user?.role === 'booster' || user?.role === 'admin') && activeTab === 'earnings',
    refetchInterval: 10000, // Poll every 10s so Discord confirmations show up quickly
  })

  // Confirm payment mutation
  const confirmPaymentMutation = useMutation({
    mutationFn: (code: string) => boosterPaymentsApi.confirm(code),
    onSuccess: () => {
      setPaymentCode('')
      queryClient.invalidateQueries({ queryKey: ['my-payments'] })
    },
  })



  if (!isAuthenticated || (user?.role !== 'booster' && user?.role !== 'admin')) {
    return (
      <div className="container mx-auto px-4 py-8">
        <div className="card p-8 text-center">
          <div className="text-4xl mb-4">🔒</div>
          <h2 className="text-xl font-bold mb-2">Booster Access Required</h2>
          <p className="text-gray-400">You need to be a booster to access this page.</p>
        </div>
      </div>
    )
  }

  const myOrdersLoading = myOrdersInProgressLoading || myOrdersCompletedLoading
  const myOrdersInProgress: Order[] = myOrdersInProgressData?.data?.orders || []
  const myOrdersCompleted: Order[] = myOrdersCompletedData?.data?.orders || []
  const myOrders: Order[] = [...myOrdersInProgress, ...myOrdersCompleted]
  const rollingOrders: Order[] = rollingOrdersData?.data || []
  const tracking: LiveTracking | undefined = trackingData?.data
  const screenshots = screenshotsData?.data || []

  const formatGold = (amount: number) => {
    if (amount === 0) return 'TBD'
    return amount.toLocaleString() + 'g'
  }

  const formatDate = (dateString: string) => {
    return new Date(dateString).toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
  }

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'pending': return 'bg-yellow-500/20 text-yellow-400'
      case 'confirmed': return 'bg-blue-500/20 text-blue-400'
      case 'rolling': return 'bg-purple-500/20 text-purple-400 animate-pulse'
      case 'in_progress': return 'bg-orange-500/20 text-orange-400'
      case 'completed': return 'bg-green-500/20 text-green-400'
      case 'cancelled': return 'bg-red-500/20 text-red-400'
      default: return 'bg-gray-500/20 text-gray-400'
    }
  }

  const handleFileUpload = async (orderId: string, file: File) => {
    const caption = prompt('Add a caption (optional):')
    uploadScreenshotMutation.mutate({ orderId, file, caption: caption || undefined })
  }

  // Countdown timer component
  const RollCountdown = ({ endTime }: { endTime: string }) => {
    const [timeLeft, setTimeLeft] = useState('')

    useEffect(() => {
      const updateTimer = () => {
        const end = new Date(endTime).getTime()
        const now = Date.now()
        const diff = end - now

        if (diff <= 0) {
          setTimeLeft('Ended')
          return
        }

        const minutes = Math.floor(diff / 60000)
        const seconds = Math.floor((diff % 60000) / 1000)
        setTimeLeft(`${minutes}:${seconds.toString().padStart(2, '0')}`)
      }

      updateTimer()
      const interval = setInterval(updateTimer, 1000)
      return () => clearInterval(interval)
    }, [endTime])

    return (
      <span className={`font-mono font-bold ${timeLeft === 'Ended' ? 'text-red-400' : 'text-wow-gold'}`}>
        {timeLeft}
      </span>
    )
  }

  return (
    <div className="container mx-auto px-4 py-6 sm:py-8">
      {/* Header */}
      <div className="text-center mb-6">
        <h1 className="text-2xl sm:text-3xl font-bold">Booster Dashboard</h1>
        <p className="text-gray-400 mb-4">Roll for orders, manage your boosts, and track progress</p>
        <div className="flex items-center justify-center gap-8">
          <div className="text-center">
            <span className="text-base text-gray-400">Active</span>
            <div className="text-wow-gold font-bold text-3xl">{myOrdersInProgress.length}</div>
          </div>
          <div className="text-center">
            <span className="text-base text-gray-400">Rolling</span>
            <div className="text-purple-400 font-bold text-3xl">{rollingOrders.length}</div>
          </div>
          <div className="text-center">
            <span className="text-base text-gray-400">Completed</span>
            <div className="text-green-400 font-bold text-3xl">{myOrdersCompleted.length}</div>
          </div>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex gap-2 mb-6 overflow-x-auto pb-2">
        <button
          onClick={() => setActiveTab('rolling')}
          className={`px-4 py-2 rounded whitespace-nowrap flex items-center gap-2 ${
            activeTab === 'rolling' ? 'bg-purple-500 text-white' : 'bg-wow-card hover:bg-wow-accent'
          }`}
        >
          <span className="animate-pulse">🎲</span> Rolling ({rollingOrders.length})
        </button>
        <button
          onClick={() => setActiveTab('my-orders')}
          className={`px-4 py-2 rounded whitespace-nowrap ${
            activeTab === 'my-orders' ? 'bg-wow-gold text-black' : 'bg-wow-card hover:bg-wow-accent'
          }`}
        >
          My Orders ({myOrdersInProgress.length + myOrdersCompleted.length})
        </button>
        <button
          onClick={() => setActiveTab('earnings')}
          className={`px-4 py-2 rounded whitespace-nowrap ${
            activeTab === 'earnings' ? 'bg-green-600 text-white' : 'bg-wow-card hover:bg-wow-accent'
          }`}
        >
          Earnings
        </button>
      </div>

      {/* Earnings Tab Content */}
      {activeTab === 'earnings' && (
        <div className="space-y-6">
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
              <div className="text-center py-8 text-gray-400">
                No confirmed payments yet
              </div>
            )}
          </div>
        </div>
      )}

      {/* Orders Grid (hide when earnings tab is active) */}
      {activeTab !== 'earnings' && (
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Orders List */}
        <div className="lg:col-span-1">
          <div className="card p-4">
            <h2 className="text-lg font-bold mb-4">
              {activeTab === 'rolling' && '🎲 Orders Open for Roll'}
              {activeTab === 'my-orders' && 'Your Assigned Orders'}
            </h2>

            {activeTab === 'rolling' && rollingLoading && (
              <div className="text-center py-8 text-gray-400">Loading...</div>
            )}

            {activeTab === 'my-orders' && myOrdersLoading && (
              <div className="text-center py-8 text-gray-400">Loading...</div>
            )}

            {activeTab === 'rolling' && !rollingLoading && rollingOrders.length === 0 && (
              <div className="text-center py-8 text-gray-400">
                <div className="text-4xl mb-2">🎲</div>
                <p>No orders currently rolling</p>
                <p className="text-sm mt-2">Check back soon!</p>
              </div>
            )}

            {activeTab === 'my-orders' && !myOrdersLoading && myOrders.length === 0 && (
              <div className="text-center py-8 text-gray-400">
                <div className="text-4xl mb-2">📋</div>
                <p>No active orders assigned to you</p>
              </div>
            )}

            <div className="space-y-3">
              {activeTab === 'rolling' && rollingOrders.map((order) => (
                <div
                  key={order.id}
                  onClick={() => setSelectedOrder(order)}
                  className={`p-4 rounded-lg cursor-pointer transition-all border-2 ${
                    selectedOrder?.id === order.id
                      ? 'bg-purple-500/20 border-purple-500'
                      : 'bg-midnight-void/50 border-transparent hover:border-purple-500/50'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2 mb-2">
                    <div className="flex-1 min-w-0">
                      <div className="font-bold text-wow-gold">{order.order_number}</div>
                      <div className="text-sm text-gray-300 truncate">{order.service_name || '[Custom]'}</div>
                    </div>
                    <div className="text-right">
                      <div className="text-sm font-medium text-green-400">
                        {formatGold(Math.floor(order.total_gold * 0.65))}
                      </div>
                      <span className={`text-xs px-2 py-0.5 rounded ${getStatusColor(order.status)}`}>
                        🎲 ROLLING
                      </span>
                    </div>
                  </div>
                  {order.roll_ends_at && (
                    <div className="flex items-center justify-between text-sm">
                      <span className="text-gray-500">Time left:</span>
                      <RollCountdown endTime={order.roll_ends_at} />
                    </div>
                  )}
                  <div className="flex items-center justify-between text-xs text-gray-500 mt-1">
                    <span>{order.character_realm} ({order.region.toUpperCase()})</span>
                    <span>{order.roll_count || 0} rolls</span>
                  </div>
                </div>
              ))}

              {activeTab === 'my-orders' && (
                <>
                  {/* In Progress Orders */}
                  {myOrdersInProgress.length > 0 && (
                    <div className="mb-4">
                      <div className="text-xs text-orange-400 font-bold uppercase tracking-wide mb-2">
                        🔄 In Progress ({myOrdersInProgress.length})
                      </div>
                      {myOrdersInProgress.map((order) => (
                        <div
                          key={order.id}
                          onClick={() => setSelectedOrder(order)}
                          className={`p-4 rounded-lg cursor-pointer transition-all mb-2 ${
                            selectedOrder?.id === order.id
                              ? 'bg-orange-500/20 border border-orange-500'
                              : 'bg-midnight-void/50 hover:bg-midnight-void/70 border border-transparent'
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="flex-1 min-w-0">
                              <div className="font-bold text-wow-gold">{order.order_number}</div>
                              <div className="text-sm text-gray-300 truncate">{order.service_name || '[Custom]'}</div>
                              <div className="text-xs text-gray-500 mt-1">
                                {order.character_name}-{order.character_realm} ({order.region.toUpperCase()})
                              </div>
                            </div>
                            <div className="text-right">
                              <div className="text-sm font-medium text-green-400">
                                {formatGold(Math.floor(order.total_gold * 0.65))}
                              </div>
                              <div className="text-xs text-gray-500">your cut</div>
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {/* Completed Orders */}
                  {myOrdersCompleted.length > 0 && (
                    <div>
                      <div className="text-xs text-green-400 font-bold uppercase tracking-wide mb-2">
                        ✅ Completed ({myOrdersCompleted.length})
                      </div>
                      {myOrdersCompleted.slice(0, 10).map((order) => (
                        <div
                          key={order.id}
                          onClick={() => setSelectedOrder(order)}
                          className={`p-4 rounded-lg cursor-pointer transition-all mb-2 ${
                            selectedOrder?.id === order.id
                              ? 'bg-green-500/20 border border-green-500'
                              : 'bg-midnight-void/50 hover:bg-midnight-void/70 border border-transparent'
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="flex-1 min-w-0">
                              <div className="font-bold text-gray-400">{order.order_number}</div>
                              <div className="text-sm text-gray-500 truncate">{order.service_name || '[Custom]'}</div>
                              <div className="text-xs text-gray-600 mt-1">
                                {order.character_name}-{order.character_realm}
                              </div>
                            </div>
                            <div className="text-right">
                              <div className="text-sm font-medium text-green-400">
                                +{formatGold(Math.floor(order.total_gold * 0.65))}
                              </div>
                              <span className="text-xs px-2 py-0.5 rounded bg-green-500/20 text-green-400">
                                completed
                              </span>
                            </div>
                          </div>
                        </div>
                      ))}
                      {myOrdersCompleted.length > 10 && (
                        <div className="text-center text-xs text-gray-500 mt-2">
                          +{myOrdersCompleted.length - 10} more completed orders
                        </div>
                      )}
                    </div>
                  )}
                </>
              )}

            </div>
          </div>
        </div>

        {/* Order Details & Actions */}
        <div className="lg:col-span-2">
          {!selectedOrder ? (
            <div className="card p-8 text-center">
              <div className="text-4xl mb-4">👈</div>
              <h3 className="text-lg font-bold mb-2">Select an Order</h3>
              <p className="text-gray-400">Click on an order to view details and take action</p>
            </div>
          ) : (
            <div className="space-y-6">
              {/* Order Info Card */}
              <div className="card p-6">
                <div className="flex items-start justify-between gap-4 mb-4">
                  <div>
                    <h2 className="text-xl font-bold text-wow-gold">{selectedOrder.order_number}</h2>
                    <p className="text-gray-400">{selectedOrder.service_name || '[Custom Order]'}</p>
                  </div>
                  <span className={`px-3 py-1 rounded ${getStatusColor(selectedOrder.status)}`}>
                    {selectedOrder.status === 'rolling' ? '🎲 ROLLING' : selectedOrder.status.replace('_', ' ')}
                  </span>
                </div>

                <div className="grid grid-cols-2 gap-4 text-sm">
                  <div>
                    <span className="text-gray-500">Character:</span>
                    <div className="font-medium">{selectedOrder.character_name}</div>
                  </div>
                  <div>
                    <span className="text-gray-500">Realm:</span>
                    <div className="font-medium">{selectedOrder.character_realm}</div>
                  </div>
                  <div>
                    <span className="text-gray-500">Region:</span>
                    <div className="font-medium">{selectedOrder.region.toUpperCase()}</div>
                  </div>
                  <div>
                    <span className="text-gray-500">Faction:</span>
                    <div className="font-medium capitalize">{selectedOrder.faction}</div>
                  </div>
                  <div>
                    <span className="text-gray-500">Total Gold:</span>
                    <div className="font-medium text-wow-gold">{formatGold(selectedOrder.total_gold)}</div>
                  </div>
                  <div>
                    <span className="text-gray-500">Your Cut (65%):</span>
                    <div className="font-medium text-green-400">
                      {(() => {
                        const myBoosterRecord = selectedOrder.order_boosters?.find(
                          (ob: OrderBooster) => ob.booster_id === user?.id
                        )
                        if (myBoosterRecord?.payout_amount != null) {
                          return formatGold(myBoosterRecord.payout_amount)
                        }
                        return selectedOrder.total_gold > 0
                          ? formatGold(Math.floor(selectedOrder.total_gold * 0.65))
                          : 'TBD'
                      })()}
                    </div>
                  </div>
                  {selectedOrder.roll_ends_at && selectedOrder.status === 'rolling' && (
                    <div className="col-span-2">
                      <span className="text-gray-500">Roll Ends In:</span>
                      <div className="font-medium text-2xl">
                        <RollCountdown endTime={selectedOrder.roll_ends_at} />
                      </div>
                    </div>
                  )}
                  <div className="col-span-2">
                    <span className="text-gray-500">Created:</span>
                    <div className="font-medium">{formatDate(selectedOrder.created_at)}</div>
                  </div>
                  {selectedOrder.notes && (
                    <div className="col-span-2">
                      <span className="text-gray-500">Notes:</span>
                      <div className="mt-1 p-3 bg-midnight-void/50 rounded text-gray-300">
                        {selectedOrder.notes}
                      </div>
                    </div>
                  )}
                </div>

                {/* Group Composition */}
                <div className="mt-6 pt-4 border-t border-gray-700">
                  <GroupComposition
                    orderBoosters={selectedOrder.order_boosters || []}
                    requiredBoosters={selectedOrder.required_boosters || 1}
                    assemblyStatus={selectedOrder.assembly_status}
                    fallbackBoosterName={selectedOrder.booster_id ? 'You' : null}
                    showPayouts={false}
                  />
                </div>

                {/* Roll Info for Rolling Orders */}
                {selectedOrder.status === 'rolling' && (
                  <div className="mt-6 p-4 bg-purple-500/10 border border-purple-500/30 rounded-lg">
                    <h3 className="text-lg font-bold text-purple-400 mb-4 flex items-center gap-2">
                      <span>🎲</span> Order Open for Roll
                    </h3>
                    <div className="text-center">
                      <p className="text-gray-300 mb-2">
                        This order is currently open for rolling.
                      </p>
                      <p className="text-sm text-gray-400">
                        Head to Discord to roll for this order!
                      </p>
                    </div>
                  </div>
                )}

              </div>

              {/* Tracking Update Section - Only for assigned orders */}
              {selectedOrder.status === 'in_progress' && selectedOrder.booster_id === user?.id && (
                <div className="card p-6">
                  <h3 className="text-lg font-bold mb-4 flex items-center gap-2">
                    <span>📍</span> Update Progress
                  </h3>

                  <div className="space-y-3">
                    {BOOST_STEPS.slice(0, -1).map((step, index) => {
                      const currentStepIndex = BOOST_STEPS.findIndex(
                        (s) => s.value === (tracking?.current_step || 'waiting')
                      )
                      const isActive = index <= currentStepIndex
                      const isCurrent = step.value === (tracking?.current_step || 'waiting')

                      return (
                        <button
                          key={step.value}
                          onClick={() =>
                            updateTrackingMutation.mutate({
                              orderId: selectedOrder.id,
                              step: step.value,
                            })
                          }
                          disabled={updateTrackingMutation.isPending}
                          className={`w-full p-4 rounded-lg text-left transition-all flex items-center gap-4 ${
                            isCurrent
                              ? 'bg-wow-gold/20 border-2 border-wow-gold'
                              : isActive
                              ? 'bg-green-500/10 border border-green-500/30'
                              : 'bg-midnight-void/50 border border-gray-700 hover:border-gray-600'
                          }`}
                        >
                          <span className="text-2xl">{step.icon}</span>
                          <div className="flex-1">
                            <div className={`font-medium ${isCurrent ? 'text-wow-gold' : ''}`}>
                              {step.label}
                            </div>
                            <div className="text-sm text-gray-500">{step.description}</div>
                          </div>
                          {isCurrent && (
                            <span className="text-xs bg-wow-gold text-black px-2 py-1 rounded">
                              CURRENT
                            </span>
                          )}
                        </button>
                      )
                    })}
                  </div>

                  {tracking?.step_updated_at && (
                    <div className="text-xs text-gray-500 mt-4 text-center">
                      Last updated: {formatDate(tracking.step_updated_at)}
                    </div>
                  )}
                </div>
              )}

              {/* Screenshot Upload Section */}
              {selectedOrder.status === 'in_progress' && selectedOrder.booster_id === user?.id && (
                <div className="card p-6">
                  <h3 className="text-lg font-bold mb-4 flex items-center gap-2">
                    <span>📸</span> Screenshots ({screenshots.length}/20)
                  </h3>

                  {/* Upload Button */}
                  <div className="mb-4">
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept="image/*"
                      onChange={(e) => {
                        const file = e.target.files?.[0]
                        if (file) {
                          handleFileUpload(selectedOrder.id, file)
                        }
                      }}
                      className="hidden"
                      id="screenshot-upload"
                    />
                    <label
                      htmlFor="screenshot-upload"
                      className="btn-secondary w-full flex items-center justify-center gap-2 cursor-pointer"
                    >
                      {uploadScreenshotMutation.isPending ? (
                        'Uploading...'
                      ) : (
                        <>
                          <span>📤</span> Upload Screenshot
                        </>
                      )}
                    </label>
                    <p className="text-xs text-gray-500 mt-2 text-center">
                      Max 5MB per image. Customer will be notified.
                    </p>
                  </div>

                  {/* Screenshots Grid */}
                  {screenshots.length > 0 && (
                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                      {screenshots.map((ss: any) => (
                        <div key={ss.id} className="relative group">
                          <img
                            src={ss.image_url}
                            alt={ss.caption || 'Screenshot'}
                            className="w-full h-24 object-cover rounded-lg"
                          />
                          {ss.caption && (
                            <div className="absolute bottom-0 left-0 right-0 bg-black/70 text-xs p-1 rounded-b-lg truncate">
                              {ss.caption}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}

                  {screenshots.length === 0 && (
                    <div className="text-center py-4 text-gray-500 text-sm">
                      No screenshots uploaded yet
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
      )}
    </div>
  )
}
