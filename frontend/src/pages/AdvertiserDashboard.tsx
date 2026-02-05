import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../context/AuthContext'
import { advertiserApi, advertiserPaymentsApi, servicesApi, marketingApi, AdvertiserOrder, AdvertiserPayment, Service, Bundle } from '../services/api'

type TabType = 'orders' | 'create' | 'earnings'

function formatGold(amount: number): string {
  return amount.toLocaleString() + 'g'
}

function formatDate(dateStr: string): string {
  return new Date(dateStr).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit'
  })
}

function getStatusColor(status: string): string {
  switch (status) {
    case 'pending': return 'bg-yellow-500/20 text-yellow-400'
    case 'confirmed': return 'bg-blue-500/20 text-blue-400'
    case 'rolling': return 'bg-purple-500/20 text-purple-400'
    case 'in_progress': return 'bg-cyan-500/20 text-cyan-400'
    case 'completed': return 'bg-green-500/20 text-green-400'
    case 'cancelled': return 'bg-red-500/20 text-red-400'
    default: return 'bg-gray-500/20 text-gray-400'
  }
}

export default function AdvertiserDashboard() {
  const { user, isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const [activeTab, setActiveTab] = useState<TabType>('orders')
  const [paymentCode, setPaymentCode] = useState('')
  const [orderStatusFilter, setOrderStatusFilter] = useState<string>('')

  // Form state for creating orders
  const [createForm, setCreateForm] = useState({
    customer_discord_id: '',
    service_id: '',
    service_name: '',
    character_name: '',
    character_realm: '',
    character_class: '',
    faction: 'horde' as 'alliance' | 'horde',
    region: 'eu' as 'eu' | 'us' | 'kr' | 'tw',
    total_gold: 0,
    notes: ''
  })

  // Check if user has advertiser access
  const hasAdvertiserAccess = user?.role === 'advertiser' || user?.role === 'admin' ||
    (user?.discord_roles && JSON.parse(user.discord_roles).includes(import.meta.env.VITE_ADVERTISER_ROLE_ID))

  // Queries
  const { data: ordersData, isLoading: ordersLoading } = useQuery({
    queryKey: ['advertiser-orders', orderStatusFilter],
    queryFn: () => advertiserApi.getMyOrders({ status: orderStatusFilter || undefined }),
    enabled: isAuthenticated && hasAdvertiserAccess
  })

  const { data: earningsData } = useQuery({
    queryKey: ['advertiser-earnings'],
    queryFn: () => advertiserApi.getEarnings(),
    enabled: isAuthenticated && hasAdvertiserAccess
  })

  const { data: paymentsData, isLoading: paymentsLoading } = useQuery({
    queryKey: ['advertiser-payments'],
    queryFn: () => advertiserPaymentsApi.getMyPayments(),
    enabled: isAuthenticated && hasAdvertiserAccess,
    refetchInterval: 10000, // Poll every 10s so Discord confirmations show up quickly
  })

  const { data: servicesData } = useQuery({
    queryKey: ['services'],
    queryFn: () => servicesApi.list(),
    enabled: isAuthenticated && hasAdvertiserAccess
  })

  const { data: bundlesData } = useQuery({
    queryKey: ['bundles', createForm.region],
    queryFn: () => marketingApi.getBundles(createForm.region),
    enabled: isAuthenticated && hasAdvertiserAccess
  })

  // Mutations
  const createOrderMutation = useMutation({
    mutationFn: advertiserApi.createOrder,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['advertiser-orders'] })
      queryClient.invalidateQueries({ queryKey: ['advertiser-earnings'] })
      setCreateForm({
        customer_discord_id: '',
        service_id: '',
        service_name: '',
        character_name: '',
        character_realm: '',
        character_class: '',
        faction: 'horde',
        region: 'eu',
        total_gold: 0,
        notes: ''
      })
      alert('Order created successfully!')
    },
    onError: (error: any) => {
      alert(error.response?.data?.detail || 'Failed to create order')
    }
  })

  const confirmPaymentMutation = useMutation({
    mutationFn: advertiserPaymentsApi.confirm,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['advertiser-payments'] })
      queryClient.invalidateQueries({ queryKey: ['advertiser-earnings'] })
      setPaymentCode('')
      alert('Payment confirmed successfully!')
    },
    onError: (error: any) => {
      alert(error.response?.data?.detail || 'Failed to confirm payment')
    }
  })

  // Access check
  if (!isAuthenticated || !hasAdvertiserAccess) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="text-center">
          <h1 className="text-2xl font-bold text-red-500 mb-4">Access Denied</h1>
          <p className="text-gray-400">You need the Advertiser role to access this page.</p>
        </div>
      </div>
    )
  }

  const orders = ordersData?.data?.orders || []
  const earnings = earningsData?.data
  const payments = paymentsData?.data
  const services: Service[] = servicesData?.data || []
  const bundles: Bundle[] = bundlesData?.data?.bundles || []

  const handleCreateOrder = (e: React.FormEvent) => {
    e.preventDefault()
    if (!createForm.customer_discord_id || !createForm.character_name || !createForm.character_realm || createForm.total_gold <= 0) {
      alert('Please fill in all required fields')
      return
    }
    createOrderMutation.mutate({
      customer_discord_id: createForm.customer_discord_id,
      service_id: createForm.service_id || undefined,
      service_name: createForm.service_name || undefined,
      character_name: createForm.character_name,
      character_realm: createForm.character_realm,
      character_class: createForm.character_class || undefined,
      faction: createForm.faction,
      region: createForm.region,
      total_gold: createForm.total_gold,
      notes: createForm.notes || undefined
    })
  }

  const handleConfirmPayment = (e: React.FormEvent) => {
    e.preventDefault()
    if (!paymentCode) return
    confirmPaymentMutation.mutate(paymentCode)
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-gray-900 via-purple-900/20 to-gray-900 p-6">
      <div className="max-w-6xl mx-auto">
        {/* Header */}
        <div className="mb-8">
          <h1 className="text-3xl font-bold text-wow-gold mb-2">Advertiser Dashboard</h1>
          <p className="text-gray-400">Manage your order bookings and earnings</p>
        </div>

        {/* Stats Cards */}
        {earnings && (
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-8">
            <div className="bg-gray-800/50 rounded-lg p-4 border border-gray-700">
              <div className="text-gray-400 text-sm">Total Orders</div>
              <div className="text-2xl font-bold text-white">{earnings.total_orders}</div>
            </div>
            <div className="bg-gray-800/50 rounded-lg p-4 border border-gray-700">
              <div className="text-gray-400 text-sm">Completed</div>
              <div className="text-2xl font-bold text-green-400">{earnings.completed_orders}</div>
            </div>
            <div className="bg-gray-800/50 rounded-lg p-4 border border-gray-700">
              <div className="text-gray-400 text-sm">Total Earnings (30%)</div>
              <div className="text-2xl font-bold text-wow-gold">{formatGold(earnings.total_earnings)}</div>
            </div>
            <div className="bg-gray-800/50 rounded-lg p-4 border border-gray-700">
              <div className="text-gray-400 text-sm">Unpaid</div>
              <div className="text-2xl font-bold text-yellow-400">{formatGold(earnings.unpaid)}</div>
            </div>
          </div>
        )}

        {/* Tabs */}
        <div className="flex space-x-4 mb-6">
          <button
            onClick={() => setActiveTab('orders')}
            className={`px-4 py-2 rounded-lg font-medium transition-colors ${
              activeTab === 'orders'
                ? 'bg-wow-gold text-black'
                : 'bg-gray-800 text-gray-300 hover:bg-gray-700'
            }`}
          >
            My Orders
          </button>
          <button
            onClick={() => setActiveTab('create')}
            className={`px-4 py-2 rounded-lg font-medium transition-colors ${
              activeTab === 'create'
                ? 'bg-wow-gold text-black'
                : 'bg-gray-800 text-gray-300 hover:bg-gray-700'
            }`}
          >
            Create Order
          </button>
          <button
            onClick={() => setActiveTab('earnings')}
            className={`px-4 py-2 rounded-lg font-medium transition-colors ${
              activeTab === 'earnings'
                ? 'bg-wow-gold text-black'
                : 'bg-gray-800 text-gray-300 hover:bg-gray-700'
            }`}
          >
            Earnings
          </button>
        </div>

        {/* Tab Content */}
        <div className="bg-gray-800/50 rounded-lg border border-gray-700 p-6">
          {/* Orders Tab */}
          {activeTab === 'orders' && (
            <div>
              <div className="flex justify-between items-center mb-4">
                <h2 className="text-xl font-bold">Orders You Created</h2>
                <select
                  value={orderStatusFilter}
                  onChange={(e) => setOrderStatusFilter(e.target.value)}
                  className="bg-gray-700 border border-gray-600 rounded px-3 py-2 text-sm"
                >
                  <option value="">All Statuses</option>
                  <option value="pending">Pending</option>
                  <option value="confirmed">Confirmed</option>
                  <option value="rolling">Rolling</option>
                  <option value="in_progress">In Progress</option>
                  <option value="completed">Completed</option>
                </select>
              </div>

              {ordersLoading ? (
                <div className="text-center py-8 text-gray-400">Loading orders...</div>
              ) : orders.length === 0 ? (
                <div className="text-center py-8 text-gray-400">
                  No orders found. Create your first order!
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full">
                    <thead>
                      <tr className="text-left text-gray-400 border-b border-gray-700">
                        <th className="pb-3 pr-4">Order</th>
                        <th className="pb-3 pr-4">Service</th>
                        <th className="pb-3 pr-4">Customer</th>
                        <th className="pb-3 pr-4">Status</th>
                        <th className="pb-3 pr-4 text-right">Gold</th>
                        <th className="pb-3 text-right">Your Cut (30%)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {orders.map((order: AdvertiserOrder) => (
                        <tr key={order.id} className="border-b border-gray-700/50">
                          <td className="py-3 pr-4">
                            <div className="font-mono text-wow-gold">{order.order_number}</div>
                            <div className="text-xs text-gray-500">{formatDate(order.created_at)}</div>
                          </td>
                          <td className="py-3 pr-4">
                            <div className="text-sm">{order.service_name || '[Custom]'}</div>
                            <div className="text-xs text-gray-500">
                              {order.character_name} - {order.character_realm}
                            </div>
                          </td>
                          <td className="py-3 pr-4 text-sm">{order.customer_name}</td>
                          <td className="py-3 pr-4">
                            <span className={`text-xs px-2 py-1 rounded ${getStatusColor(order.status)}`}>
                              {order.status.toUpperCase()}
                            </span>
                          </td>
                          <td className="py-3 pr-4 text-right font-medium">{formatGold(order.total_gold)}</td>
                          <td className="py-3 text-right font-medium text-green-400">
                            {formatGold(order.advertiser_cut)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {/* Create Order Tab */}
          {activeTab === 'create' && (
            <div>
              <h2 className="text-xl font-bold mb-4">Book Order for Customer</h2>
              <form onSubmit={handleCreateOrder} className="space-y-4 max-w-2xl">
                <div>
                  <label className="block text-sm text-gray-400 mb-1">Customer Discord ID *</label>
                  <input
                    type="text"
                    value={createForm.customer_discord_id}
                    onChange={(e) => setCreateForm({ ...createForm, customer_discord_id: e.target.value })}
                    placeholder="123456789012345678"
                    className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2"
                    required
                  />
                  <p className="text-xs text-gray-500 mt-1">Right-click user in Discord, Copy User ID</p>
                </div>

                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm text-gray-400 mb-1">Service or Bundle (optional)</label>
                    <select
                      value={createForm.service_id}
                      onChange={(e) => {
                        const value = e.target.value
                        // Check if it's a bundle (prefixed with 'bundle:')
                        if (value.startsWith('bundle:')) {
                          const bundleId = value.replace('bundle:', '')
                          const bundle = bundles.find(b => b.id === bundleId)
                          if (bundle) {
                            setCreateForm({
                              ...createForm,
                              service_id: '',
                              service_name: `[BUNDLE] ${bundle.name}`,
                              total_gold: bundle.price
                            })
                          }
                        } else {
                          setCreateForm({ ...createForm, service_id: value, service_name: '' })
                        }
                      }}
                      className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2"
                    >
                      <option value="">Custom Order</option>
                      {services.length > 0 && (
                        <optgroup label="Services">
                          {services.map((service) => (
                            <option key={service.id} value={service.id}>{service.name}</option>
                          ))}
                        </optgroup>
                      )}
                      {bundles.length > 0 && (
                        <optgroup label="Bundles">
                          {bundles.map((bundle) => (
                            <option key={bundle.id} value={`bundle:${bundle.id}`}>
                              {bundle.name} ({formatGold(bundle.price)})
                            </option>
                          ))}
                        </optgroup>
                      )}
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm text-gray-400 mb-1">Custom Service Name</label>
                    <input
                      type="text"
                      value={createForm.service_name}
                      onChange={(e) => setCreateForm({ ...createForm, service_name: e.target.value })}
                      placeholder="e.g., Heroic Raid Clear"
                      className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2"
                      disabled={!!createForm.service_id || createForm.service_name.startsWith('[BUNDLE]')}
                    />
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm text-gray-400 mb-1">Character Name *</label>
                    <input
                      type="text"
                      value={createForm.character_name}
                      onChange={(e) => setCreateForm({ ...createForm, character_name: e.target.value })}
                      className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2"
                      required
                    />
                  </div>
                  <div>
                    <label className="block text-sm text-gray-400 mb-1">Realm *</label>
                    <input
                      type="text"
                      value={createForm.character_realm}
                      onChange={(e) => setCreateForm({ ...createForm, character_realm: e.target.value })}
                      className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2"
                      required
                    />
                  </div>
                </div>

                <div className="grid grid-cols-3 gap-4">
                  <div>
                    <label className="block text-sm text-gray-400 mb-1">Region</label>
                    <select
                      value={createForm.region}
                      onChange={(e) => setCreateForm({ ...createForm, region: e.target.value as any })}
                      className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2"
                    >
                      <option value="eu">EU</option>
                      <option value="us">US</option>
                      <option value="kr">KR</option>
                      <option value="tw">TW</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm text-gray-400 mb-1">Faction</label>
                    <select
                      value={createForm.faction}
                      onChange={(e) => setCreateForm({ ...createForm, faction: e.target.value as any })}
                      className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2"
                    >
                      <option value="horde">Horde</option>
                      <option value="alliance">Alliance</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm text-gray-400 mb-1">Total Gold *</label>
                    <input
                      type="number"
                      value={createForm.total_gold}
                      onChange={(e) => setCreateForm({ ...createForm, total_gold: parseInt(e.target.value) || 0 })}
                      className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2"
                      min="1"
                      required
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-sm text-gray-400 mb-1">Notes (optional)</label>
                  <textarea
                    value={createForm.notes}
                    onChange={(e) => setCreateForm({ ...createForm, notes: e.target.value })}
                    className="w-full bg-gray-700 border border-gray-600 rounded px-3 py-2 h-24"
                    placeholder="Any additional details..."
                  />
                </div>

                <div className="pt-2">
                  <button
                    type="submit"
                    disabled={createOrderMutation.isPending}
                    className="bg-wow-gold text-black font-bold px-6 py-2 rounded hover:bg-yellow-500 disabled:opacity-50"
                  >
                    {createOrderMutation.isPending ? 'Creating...' : 'Create Order'}
                  </button>
                  {createForm.total_gold > 0 && (
                    <span className="ml-4 text-gray-400">
                      Your earnings: <span className="text-green-400 font-bold">{formatGold(Math.floor(createForm.total_gold * 0.30))}</span>
                    </span>
                  )}
                </div>
              </form>
            </div>
          )}

          {/* Earnings Tab */}
          {activeTab === 'earnings' && (
            <div>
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
                                Expires: {formatDate(payment.expires_at)}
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
                                {payment.confirmed_at ? formatDate(payment.confirmed_at) : ''}
                              </div>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {(!payments?.pending?.length && !payments?.confirmed?.length) && (
                    <div className="text-center py-8 text-gray-400">
                      No payment history yet.
                    </div>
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
          )}
        </div>
      </div>
    </div>
  )
}
