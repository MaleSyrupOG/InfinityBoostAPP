import { useState, useRef } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../context/AuthContext'
import { ordersApi, customerExperienceApi, Order, LiveTracking } from '../services/api'

const BOOST_STEPS = [
  { value: 'waiting', label: 'Waiting to Start', icon: '⏳', description: 'Order received, preparing to begin' },
  { value: 'preparing', label: 'Preparing', icon: '⚙️', description: 'Getting character/account ready' },
  { value: 'in_progress', label: 'In Progress', icon: '🎮', description: 'Actively working on the boost' },
  { value: 'final_stage', label: 'Final Stage', icon: '🏁', description: 'Almost done, finishing up objectives' },
  { value: 'wrapping_up', label: 'Wrapping Up', icon: '✨', description: 'Final checks and cleanup' },
  { value: 'completed', label: 'Completed', icon: '🏆', description: 'Boost finished successfully' },
]

export default function BoosterDashboard() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const [activeTab, setActiveTab] = useState<'my-orders' | 'available'>('my-orders')
  const [selectedOrder, setSelectedOrder] = useState<Order | null>(null)
  const [uploadingOrderId, setUploadingOrderId] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  // Fetch booster's assigned orders
  const { data: myOrdersData, isLoading: myOrdersLoading } = useQuery({
    queryKey: ['booster-orders', 'in_progress'],
    queryFn: () => ordersApi.list({ status: 'in_progress' }),
    enabled: isAuthenticated && (user?.role === 'booster' || user?.role === 'admin'),
  })

  // Fetch available orders (confirmed, waiting for booster)
  const { data: availableOrdersData, isLoading: availableLoading } = useQuery({
    queryKey: ['available-orders'],
    queryFn: () => ordersApi.list({ status: 'confirmed' }),
    enabled: isAuthenticated && (user?.role === 'booster' || user?.role === 'admin'),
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
      setUploadingOrderId(null)
      if (fileInputRef.current) fileInputRef.current.value = ''
    },
  })

  // Claim order mutation
  const claimOrderMutation = useMutation({
    mutationFn: (orderId: string) => ordersApi.claim(orderId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['booster-orders'] })
      queryClient.invalidateQueries({ queryKey: ['available-orders'] })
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

  const myOrders: Order[] = (myOrdersData?.data?.orders || []).filter(
    (o: Order) => o.booster_id === user?.id
  )
  const availableOrders: Order[] = availableOrdersData?.data?.orders || []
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
      case 'in_progress': return 'bg-purple-500/20 text-purple-400'
      case 'completed': return 'bg-green-500/20 text-green-400'
      case 'cancelled': return 'bg-red-500/20 text-red-400'
      default: return 'bg-gray-500/20 text-gray-400'
    }
  }

  const handleFileUpload = async (orderId: string, file: File) => {
    const caption = prompt('Add a caption (optional):')
    uploadScreenshotMutation.mutate({ orderId, file, caption: caption || undefined })
  }

  return (
    <div className="container mx-auto px-4 py-6 sm:py-8">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold">Booster Dashboard</h1>
          <p className="text-gray-400">Manage your assigned orders and track progress</p>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-sm text-gray-400">Active Orders:</span>
          <span className="text-wow-gold font-bold text-xl">{myOrders.length}</span>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex gap-2 mb-6 overflow-x-auto pb-2">
        <button
          onClick={() => setActiveTab('my-orders')}
          className={`px-4 py-2 rounded whitespace-nowrap ${
            activeTab === 'my-orders' ? 'bg-wow-gold text-black' : 'bg-wow-card hover:bg-wow-accent'
          }`}
        >
          My Orders ({myOrders.length})
        </button>
        <button
          onClick={() => setActiveTab('available')}
          className={`px-4 py-2 rounded whitespace-nowrap ${
            activeTab === 'available' ? 'bg-wow-gold text-black' : 'bg-wow-card hover:bg-wow-accent'
          }`}
        >
          Available ({availableOrders.length})
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Orders List */}
        <div className="lg:col-span-1">
          <div className="card p-4">
            <h2 className="text-lg font-bold mb-4">
              {activeTab === 'my-orders' ? 'Your Assigned Orders' : 'Available to Claim'}
            </h2>

            {activeTab === 'my-orders' && myOrdersLoading && (
              <div className="text-center py-8 text-gray-400">Loading...</div>
            )}

            {activeTab === 'available' && availableLoading && (
              <div className="text-center py-8 text-gray-400">Loading...</div>
            )}

            {activeTab === 'my-orders' && !myOrdersLoading && myOrders.length === 0 && (
              <div className="text-center py-8 text-gray-400">
                <div className="text-4xl mb-2">📋</div>
                <p>No active orders assigned to you</p>
              </div>
            )}

            {activeTab === 'available' && !availableLoading && availableOrders.length === 0 && (
              <div className="text-center py-8 text-gray-400">
                <div className="text-4xl mb-2">✅</div>
                <p>No orders waiting for boosters</p>
              </div>
            )}

            <div className="space-y-3">
              {(activeTab === 'my-orders' ? myOrders : availableOrders).map((order) => (
                <div
                  key={order.id}
                  onClick={() => setSelectedOrder(order)}
                  className={`p-4 rounded-lg cursor-pointer transition-all ${
                    selectedOrder?.id === order.id
                      ? 'bg-wow-gold/20 border border-wow-gold'
                      : 'bg-midnight-void/50 hover:bg-midnight-void/70'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex-1 min-w-0">
                      <div className="font-bold text-wow-gold">{order.order_number}</div>
                      <div className="text-sm text-gray-300 truncate">{order.service_name || '[Custom]'}</div>
                      <div className="text-xs text-gray-500 mt-1">
                        {order.character_name} @ {order.character_realm}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="text-sm font-medium">{formatGold(order.total_gold)}</div>
                      <span className={`text-xs px-2 py-0.5 rounded ${getStatusColor(order.status)}`}>
                        {order.status.replace('_', ' ')}
                      </span>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Order Details & Actions */}
        <div className="lg:col-span-2">
          {!selectedOrder ? (
            <div className="card p-8 text-center">
              <div className="text-4xl mb-4">👈</div>
              <h3 className="text-lg font-bold mb-2">Select an Order</h3>
              <p className="text-gray-400">Click on an order to view details and manage it</p>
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
                    {selectedOrder.status.replace('_', ' ')}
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
                    <span className="text-gray-500">Your Cut (70%):</span>
                    <div className="font-medium text-green-400">
                      {selectedOrder.total_gold > 0
                        ? formatGold(Math.floor(selectedOrder.total_gold * 0.7))
                        : 'TBD'}
                    </div>
                  </div>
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

                {/* Claim Button for Available Orders */}
                {activeTab === 'available' && selectedOrder.status === 'confirmed' && (
                  <button
                    onClick={() => claimOrderMutation.mutate(selectedOrder.id)}
                    disabled={claimOrderMutation.isPending}
                    className="btn-primary w-full mt-6"
                  >
                    {claimOrderMutation.isPending ? 'Claiming...' : '🎯 Claim This Order'}
                  </button>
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
                          setUploadingOrderId(selectedOrder.id)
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
    </div>
  )
}
