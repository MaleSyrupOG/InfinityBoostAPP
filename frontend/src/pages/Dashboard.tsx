import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../context/AuthContext'
import { ordersApi, Order } from '../services/api'
import { Link, Navigate, useNavigate } from 'react-router'
import SavedCharacters from '../components/SavedCharacters'
import OrderFavorites from '../components/OrderFavorites'
import { SEO } from '../components/SEO'
import { LineChart, Line, ResponsiveContainer } from 'recharts'

const statusConfig: Record<string, { label: string; color: string; bg: string }> = {
  pending: { label: 'Pending', color: 'text-yellow-400', bg: 'bg-yellow-400/20' },
  confirmed: { label: 'Confirmed', color: 'text-green-400', bg: 'bg-green-400/20' },
  rolling: { label: 'Finding Booster', color: 'text-purple-400', bg: 'bg-purple-400/20' },
  in_progress: { label: 'In Progress', color: 'text-blue-400', bg: 'bg-blue-400/20' },
  completed: { label: 'Completed', color: 'text-wow-gold', bg: 'bg-wow-gold/20' },
  cancelled: { label: 'Cancelled', color: 'text-red-400', bg: 'bg-red-400/20' },
}

// Dummy data for sparklines
const dummyData1 = [{v:10}, {v:12}, {v:15}, {v:18}, {v:16}, {v:25}, {v:22}, {v:30}]
const dummyData2 = [{v:5}, {v:8}, {v:12}, {v:9}, {v:15}, {v:18}, {v:16}, {v:22}]
const dummyData3 = [{v:2}, {v:4}, {v:3}, {v:7}, {v:10}, {v:8}, {v:15}, {v:20}]
const dummyData4 = [{v:50}, {v:120}, {v:80}, {v:150}, {v:200}, {v:180}, {v:250}, {v:300}]

function Dashboard() {
  const { user, isAuthenticated } = useAuth()
  const navigate = useNavigate()

  const { data: ordersData, isLoading } = useQuery({
    queryKey: ['my-orders'],
    queryFn: () => ordersApi.list({ page: 1, page_size: 50, my_orders: true }),
    enabled: isAuthenticated,
  })

  if (!isAuthenticated) {
    return <Navigate to="/" replace />
  }

  const orders: Order[] = ordersData?.data?.orders || []

  const formatGold = (amount: number) => {
    return amount.toLocaleString()
  }

  // Check if order is a custom order (price TBD)
  const isCustomOrder = (order: Order) => order.total_gold === 0

  const formatOrderPrice = (order: Order) => {
    if (isCustomOrder(order)) {
      return 'Price TBD'
    }
    return `${formatGold(order.total_gold)}g`
  }

  const formatDate = (dateString: string) => {
    return new Date(dateString).toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
  }

  // Stats
  const totalOrders = orders.length
  const activeOrders = orders.filter(
    (o) => o.status === 'confirmed' || o.status === 'in_progress'
  ).length
  const completedOrders = orders.filter((o) => o.status === 'completed').length
  const totalSpent = orders
    .filter((o) => o.status === 'completed')
    .reduce((sum, o) => sum + o.total_gold, 0)

  return (
    <div className="py-8 sm:py-12">
      <SEO
        title="Dashboard"
        description="Your Infinity Boost dashboard."
        keywords="dashboard, orders, WoW boost"
        noIndex
      />
      <div className="container mx-auto px-4">
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6 sm:mb-8">
          <div>
            <h1 className="text-2xl sm:text-3xl font-bold">Dashboard</h1>
            <p className="text-sm sm:text-base text-gray-400">Welcome back, {user?.discord_username}</p>
          </div>
          <Link to="/services" className="btn-primary w-full sm:w-auto text-center">
            New Order
          </Link>
        </div>

        {/* Stats */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 sm:gap-4 mb-6 sm:mb-8">
          <div className="card relative overflow-hidden group p-4 sm:p-6">
            <div className="relative z-10">
              <div className="text-xl sm:text-3xl font-black drop-shadow-md text-wow-gold">{totalOrders}</div>
              <div className="text-gray-400 text-xs sm:text-sm font-medium uppercase tracking-wider">Total Orders</div>
            </div>
            <div className="absolute inset-0 opacity-10 group-hover:opacity-20 transition-opacity duration-300 pointer-events-none">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={dummyData1}>
                  <Line type="monotone" dataKey="v" stroke="#FFD100" strokeWidth={3} dot={false} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
          <div className="card relative overflow-hidden group p-4 sm:p-6">
            <div className="relative z-10">
              <div className="text-xl sm:text-3xl font-black drop-shadow-md text-blue-400">{activeOrders}</div>
              <div className="text-gray-400 text-xs sm:text-sm font-medium uppercase tracking-wider">Active Orders</div>
            </div>
             <div className="absolute inset-0 opacity-10 group-hover:opacity-20 transition-opacity duration-300 pointer-events-none">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={dummyData2}>
                  <Line type="monotone" dataKey="v" stroke="#60A5FA" strokeWidth={3} dot={false} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
          <div className="card relative overflow-hidden group p-4 sm:p-6">
            <div className="relative z-10">
              <div className="text-xl sm:text-3xl font-black drop-shadow-md text-green-400">{completedOrders}</div>
              <div className="text-gray-400 text-xs sm:text-sm font-medium uppercase tracking-wider">Completed</div>
            </div>
            <div className="absolute inset-0 opacity-10 group-hover:opacity-20 transition-opacity duration-300 pointer-events-none">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={dummyData3}>
                  <Line type="monotone" dataKey="v" stroke="#4ADE80" strokeWidth={3} dot={false} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
          <div className="card relative overflow-hidden group p-4 sm:p-6">
            <div className="relative z-10">
              <div className="text-lg sm:text-3xl font-black drop-shadow-md text-wow-gold">
                {formatGold(totalSpent)}g
              </div>
              <div className="text-gray-400 text-xs sm:text-sm font-medium uppercase tracking-wider">Total Spent</div>
            </div>
            <div className="absolute inset-0 opacity-10 group-hover:opacity-20 transition-opacity duration-300 pointer-events-none">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={dummyData4}>
                  <Line type="monotone" dataKey="v" stroke="#FFD100" strokeWidth={3} dot={false} isAnimationActive={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>

        {/* Orders List */}
        <div className="card p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold mb-4">Your Orders</h2>

          {isLoading ? (
            <div className="text-center py-8 text-gray-400">Loading orders...</div>
          ) : orders.length === 0 ? (
            <div className="text-center py-8">
              <p className="text-sm sm:text-base text-gray-400 mb-4">You haven't placed any orders yet.</p>
              <Link to="/services" className="btn-primary">
                Browse Services
              </Link>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="text-left text-gray-400 border-b border-gray-700">
                    <th className="pb-3 pr-4">Order</th>
                    <th className="pb-3 pr-4">Character</th>
                    <th className="pb-3 pr-4">Status</th>
                    <th className="pb-3 pr-4">Total</th>
                    <th className="pb-3 pr-4">Date</th>
                    <th className="pb-3">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {orders.map((order) => (
                    <tr key={order.id} className="border-b border-gray-800 hover:bg-white/5 transition-colors duration-200 cursor-pointer">
                      <td className="py-4 pr-4">
                        <span className="font-mono font-bold">{order.order_number}</span>
                      </td>
                      <td className="py-4 pr-4">
                        <div>{order.character_name}</div>
                        <div className="text-sm text-gray-400">
                          {order.character_realm} ({order.region.toUpperCase()})
                        </div>
                      </td>
                      <td className="py-4 pr-4">
                        <span
                          className={`px-2 py-1 rounded text-sm ${
                            statusConfig[order.status].bg
                          } ${statusConfig[order.status].color}`}
                        >
                          {statusConfig[order.status].label}
                        </span>
                      </td>
                      <td className="py-4 pr-4">
                        <div className={`font-bold ${isCustomOrder(order) ? 'text-purple-400' : 'text-wow-gold'}`}>
                          {formatOrderPrice(order)}
                        </div>
                        {!isCustomOrder(order) && order.gold_paid < order.total_gold && (
                          <div className="text-xs text-yellow-400">
                            Paid: {formatGold(order.gold_paid)}g
                          </div>
                        )}
                      </td>
                      <td className="py-4 pr-4 text-gray-400">
                        {formatDate(order.created_at)}
                      </td>
                      <td className="py-4">
                        <div className="flex items-center gap-3">
                          <Link
                            to={`/lookup?order=${order.order_number}`}
                            className="text-wow-gold hover:underline"
                          >
                            View
                          </Link>
                          {order.status === 'completed' && order.service_id && (
                            <button
                              onClick={() => navigate(`/service/${order.service_id}?reorder=${order.id}`)}
                              className="text-xs text-blue-400 hover:text-blue-300 hover:underline"
                              aria-label="Reorder this service"
                            >
                              Reorder
                            </button>
                          )}
                          {order.status !== 'cancelled' && order.status !== 'pending' && (
                            <Link
                              to={`/disputes?order=${order.id}`}
                              className="text-xs text-red-400 hover:text-red-300 hover:underline"
                            >
                              Report Issue
                            </Link>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Quick Reorder (Favorites) Section */}
        <div className="mt-8">
          <OrderFavorites />
        </div>

        {/* Saved Characters Section */}
        <div className="mt-8">
          <SavedCharacters />
        </div>

        {/* Profile Section */}
        <div className="card mt-6 sm:mt-8 p-4 sm:p-6">
          <h2 className="text-lg sm:text-xl font-bold mb-4">Profile</h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 sm:gap-6">
            <div>
              <label className="block text-sm text-gray-400 mb-1">Discord</label>
              <div className="flex items-center space-x-3">
                {user?.discord_avatar && (
                  <img
                    src={user.discord_avatar}
                    alt=""
                    className="w-8 h-8 sm:w-10 sm:h-10 rounded-full"
                  />
                )}
                <span className="font-medium text-sm sm:text-base">{user?.discord_username}</span>
              </div>
            </div>
            <div>
              <label className="block text-sm text-gray-400 mb-1">Battle Tag</label>
              <input
                type="text"
                className="input"
                placeholder="YourTag#1234"
                defaultValue={user?.battle_tag || ''}
              />
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

export default Dashboard
