import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../context/AuthContext'
import { adminApi } from '../services/api'
import { hasRole } from '../services/api/auth'
import { Navigate } from 'react-router'
import { SEO } from '../components/SEO'

import OrdersTab from './admin/tabs/OrdersTab'
import ServicesTab from './admin/tabs/ServicesTab'
import TransactionsTab from './admin/tabs/TransactionsTab'
import BoosterPaysTab from './admin/tabs/BoosterPaysTab'
import AdvertiserPaysTab from './admin/tabs/AdvertiserPaysTab'
import ApplicationsTab from './admin/tabs/ApplicationsTab'
import ReviewsTab from './admin/tabs/ReviewsTab'
import AnalyticsTab from './admin/tabs/AnalyticsTab'
import OperationsTab from './admin/tabs/OperationsTab'
import AuditLogTab from './admin/tabs/AuditLogTab'
import WebhooksTab from './admin/tabs/WebhooksTab'
import BulkImportTab from './admin/tabs/BulkImportTab'
import UsersTab from './admin/tabs/UsersTab'
import StatsTab from './admin/tabs/StatsTab'
import MilestonesTab from './admin/tabs/MilestonesTab'
import PartnersTab from './admin/tabs/PartnersTab'

type AdminTab =
  | 'orders'
  | 'users'
  | 'services'
  | 'transactions'
  | 'booster-pays'
  | 'advertiser-pays'
  | 'applications'
  | 'reviews'
  | 'analytics'
  | 'operations'
  | 'audit'
  | 'webhooks'
  | 'import'
  | 'milestones'
  | 'partners'
  | 'stats'

const TAB_ORDER: AdminTab[] = [
  'orders',
  'services',
  'transactions',
  'booster-pays',
  'advertiser-pays',
  'applications',
  'reviews',
  'milestones',
  'analytics',
  'operations',
  'audit',
  'webhooks',
  'partners',
  'import',
  'users',
  'stats',
]

const TAB_LABELS: Record<AdminTab, string> = {
  orders: 'Orders',
  services: 'Services',
  transactions: 'Transactions',
  'booster-pays': 'Booster Pays',
  'advertiser-pays': 'Advertiser Pays',
  applications: 'Applications',
  reviews: 'Reviews',
  milestones: 'Milestones',
  analytics: 'Analytics',
  operations: 'Operations',
  audit: 'Audit Log',
  webhooks: 'Webhooks',
  partners: 'Partners',
  import: 'Import',
  users: 'Users',
  stats: 'Stats',
}

const formatGold = (amount: number) => amount.toLocaleString()

function AdminDashboard() {
  const { user, isAuthenticated } = useAuth()
  const [activeTab, setActiveTab] = useState<AdminTab>('orders')

  const { data: statsData } = useQuery({
    queryKey: ['admin-stats'],
    queryFn: () => adminApi.getStats(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })

  if (!isAuthenticated) {
    return <Navigate to="/" replace />
  }

  if (!hasRole(user, 'admin')) {
    return (
      <div className="py-12">
        <div className="container mx-auto px-4 text-center">
          <h1 className="text-3xl font-bold text-red-400">Access Denied</h1>
          <p className="text-gray-400 mt-4">You don't have permission to view this page.</p>
        </div>
      </div>
    )
  }

  const stats = statsData?.data || {
    total_orders: 0,
    orders_by_status: {},
    total_gold_earned: 0,
    orders_today: 0,
  }

  return (
    <div className="py-6 sm:py-12">
      <SEO title="Admin" description="Infinity Boost admin dashboard." keywords="admin" noIndex />
      <div className="container mx-auto px-4">
        <h1 className="text-2xl sm:text-3xl font-bold mb-6 sm:mb-8">Admin Dashboard</h1>

        {/* Stats Overview */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 sm:gap-4 mb-6 sm:mb-8">
          <div className="card p-4 sm:p-6">
            <div className="text-xl sm:text-3xl font-bold text-wow-gold">{stats.total_orders}</div>
            <div className="text-gray-400 text-xs sm:text-sm">Total Orders</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-xl sm:text-3xl font-bold text-blue-400">{stats.orders_today}</div>
            <div className="text-gray-400 text-xs sm:text-sm">Today</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-xl sm:text-3xl font-bold text-yellow-400">
              {stats.orders_by_status?.pending || 0}
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Pending</div>
          </div>
          <div className="card p-4 sm:p-6">
            <div className="text-lg sm:text-3xl font-bold text-green-400">
              {formatGold(stats.total_gold_earned)}g
            </div>
            <div className="text-gray-400 text-xs sm:text-sm">Server Revenue</div>
          </div>
        </div>

        {/* Tabs - scrollable on mobile */}
        <div className="overflow-x-auto mb-6 -mx-4 px-4 sm:mx-0 sm:px-0">
          <div className="flex space-x-2 sm:space-x-4 min-w-max">
            {TAB_ORDER.map((tab) => (
              <button
                key={tab}
                onClick={() => setActiveTab(tab)}
                className={`px-3 sm:px-4 py-2 rounded whitespace-nowrap text-sm sm:text-base ${
                  activeTab === tab ? 'bg-wow-gold text-black' : 'bg-wow-card hover:bg-wow-accent'
                }`}
              >
                {TAB_LABELS[tab]}
              </button>
            ))}
          </div>
        </div>

        {/* Tab Content */}
        {activeTab === 'orders' && <OrdersTab />}
        {activeTab === 'services' && <ServicesTab />}
        {activeTab === 'transactions' && <TransactionsTab />}
        {activeTab === 'booster-pays' && <BoosterPaysTab />}
        {activeTab === 'advertiser-pays' && <AdvertiserPaysTab />}
        {activeTab === 'applications' && <ApplicationsTab />}
        {activeTab === 'reviews' && <ReviewsTab />}
        {activeTab === 'milestones' && <MilestonesTab />}
        {activeTab === 'analytics' && <AnalyticsTab />}
        {activeTab === 'operations' && <OperationsTab />}
        {activeTab === 'audit' && <AuditLogTab />}
        {activeTab === 'webhooks' && <WebhooksTab />}
        {activeTab === 'partners' && <PartnersTab />}
        {activeTab === 'import' && <BulkImportTab />}
        {activeTab === 'users' && <UsersTab />}
        {activeTab === 'stats' && <StatsTab />}
      </div>
    </div>
  )
}

export default AdminDashboard
