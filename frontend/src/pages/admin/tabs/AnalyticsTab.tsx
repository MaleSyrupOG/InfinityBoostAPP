import { counted, formatDuration, formatGold, formatPercent } from '../../../utils/format'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { analyticsApi, categoryName } from '../../../services/api'
import type { BoosterPerformanceEntry, AdvertiserEntry, CustomerLTVEntry } from '../../../services/api/analytics'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
} from 'recharts'
import { CHART_COLORS, CHART_MARGINS, TOOLTIP_STYLE, ANIMATION_DURATION } from '../../../components/admin/charts/chartTheme'
import { RevenueChart } from '../../../components/admin/charts/RevenueChart'
import { OrderVolumeChart } from '../../../components/admin/charts/OrderVolumeChart'
import { ServicePopularityChart } from '../../../components/admin/charts/ServicePopularityChart'
import { PeakHoursHeatmap } from '../../../components/admin/charts/PeakHoursHeatmap'
import { DataTable, type Column } from '../../../components/admin/shared/DataTable'
import { SlidePanel } from '../../../components/admin/shared/SlidePanel'
import { FailedQuery } from '../../../components/ui/QueryError'
import { BoosterTrendsPanel } from '../../../components/admin/charts/BoosterTrendsPanel'

function ChartSkeleton({ height = 'h-[200px]' }: { height?: string }) {
  return (
    <div className="card p-6">
      <div className="h-5 w-40 bg-wow-accent/50 animate-pulse rounded mb-4" />
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
        {[...Array(4)].map((_, i) => (
          <div key={i} className="bg-midnight-deep rounded-lg p-4 animate-pulse">
            <div className="h-7 w-20 bg-wow-accent/40 rounded mx-auto mb-2" />
            <div className="h-3 w-16 bg-wow-accent/30 rounded mx-auto" />
          </div>
        ))}
      </div>
      <div className={`${height} bg-wow-accent/20 animate-pulse rounded`} />
    </div>
  )
}

function ServiceSkeleton() {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <div className="card p-6">
        <div className="h-5 w-32 bg-wow-accent/50 animate-pulse rounded mb-4" />
        <div className="space-y-3">
          {[...Array(5)].map((_, i) => (
            <div key={i} className="flex items-center justify-between animate-pulse">
              <div className="flex items-center gap-3">
                <div className="h-6 w-8 bg-wow-accent/40 rounded" />
                <div>
                  <div className="h-4 w-32 bg-wow-accent/40 rounded mb-1" />
                  <div className="h-3 w-20 bg-wow-accent/30 rounded" />
                </div>
              </div>
              <div className="text-right">
                <div className="h-4 w-16 bg-wow-accent/40 rounded mb-1" />
                <div className="h-3 w-12 bg-wow-accent/30 rounded" />
              </div>
            </div>
          ))}
        </div>
      </div>
      <div className="card p-6">
        <div className="h-5 w-40 bg-wow-accent/50 animate-pulse rounded mb-4" />
        <div className="space-y-3">
          {[...Array(4)].map((_, i) => (
            <div key={i} className="animate-pulse">
              <div className="flex justify-between mb-1">
                <div className="h-4 w-24 bg-wow-accent/40 rounded" />
                <div className="h-4 w-32 bg-wow-accent/30 rounded" />
              </div>
              <div className="w-full bg-gray-700 rounded-full h-2">
                <div className="bg-wow-accent/40 h-2 rounded-full" style={{ width: `${60 - i * 12}%` }} />
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

export default function AnalyticsTab() {
  const { user, isAuthenticated } = useAuth()
  const [analyticsDays, setAnalyticsDays] = useState(30)

  const volumeQuery = useQuery({
    queryKey: ['analytics-orders', analyticsDays],
    queryFn: () => analyticsApi.getOrderVolume(analyticsDays),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const { data: orderVolumeData, isLoading: volumeLoading } = volumeQuery

  const revenueQuery = useQuery({
    queryKey: ['analytics-revenue', analyticsDays],
    queryFn: () => analyticsApi.getRevenue(analyticsDays),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const { data: revenueData, isLoading: revenueLoading } = revenueQuery

  const popularityQuery = useQuery({
    queryKey: ['analytics-services', analyticsDays],
    queryFn: () => analyticsApi.getServicePopularity(analyticsDays),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const { data: servicePopularityData, isLoading: popularityLoading } = popularityQuery

  const peakHoursQuery = useQuery({
    queryKey: ['analytics-peak-hours', analyticsDays],
    queryFn: () => analyticsApi.getPeakHours(analyticsDays),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const { data: peakHoursData, isLoading: peakHoursLoading } = peakHoursQuery

  const retentionQuery = useQuery({
    queryKey: ['analytics-retention', analyticsDays],
    queryFn: () => analyticsApi.getCustomerRetention(analyticsDays > 90 ? analyticsDays : 90),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const { data: retentionData, isLoading: retentionLoading } = retentionQuery

  const ltvQuery = useQuery({
    queryKey: ['analytics-customer-ltv', analyticsDays],
    queryFn: () => analyticsApi.getCustomerLTV(analyticsDays > 90 ? analyticsDays : 90),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const { data: customerLtvData, isLoading: ltvLoading } = ltvQuery

  const advertiserQuery = useQuery({
    queryKey: ['analytics-advertiser', analyticsDays],
    queryFn: () => analyticsApi.getAdvertiserAnalytics(analyticsDays),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const { data: advertiserData, isLoading: advertiserLoading } = advertiserQuery

  const boosterPerfQuery = useQuery({
    queryKey: ['analytics-booster-performance'],
    queryFn: () => analyticsApi.getBoosterPerformance(),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const { data: boosterPerfData, isLoading: boosterPerfLoading } = boosterPerfQuery

  const [selectedBooster, setSelectedBooster] = useState<BoosterPerformanceEntry | null>(null)

  const boosterColumns: Column<BoosterPerformanceEntry>[] = [
    {
      key: 'name', header: 'Booster', sortable: true,
      render: (row) => (
        <div className="flex items-center gap-2">
          {row.avatar ? (
            <img src={row.avatar} alt="" className="w-6 h-6 rounded-full" />
          ) : (
            <div className="w-6 h-6 rounded-full bg-gray-700 flex items-center justify-center text-xs">🎮</div>
          )}
          <span>{row.name}</span>
          <span className={`w-2 h-2 rounded-full ${row.is_available ? 'bg-green-500' : 'bg-gray-500'}`} />
        </div>
      ),
    },
    {
      key: 'total_completed', header: 'Completions', sortable: true,
      render: (row) => <span className="font-mono">{row.total_completed}</span>,
    },
    {
      key: 'average_rating', header: 'Rating', sortable: true,
      render: (row) => row.average_rating !== null
        ? <span className="text-wow-gold">★ {row.average_rating.toFixed(1)}</span>
        : <span className="text-gray-500">N/A</span>,
    },
    {
      key: 'avg_response_minutes', header: 'Avg Response', sortable: true,
      render: (row) => row.avg_response_minutes !== null
        ? <span>{formatDuration(row.avg_response_minutes)}</span>
        : <span className="text-gray-500">N/A</span>,
    },
    {
      key: 'acceptance_rate', header: 'Accept Rate', sortable: true,
      render: (row) => row.acceptance_rate !== null
        ? <span>{formatPercent(row.acceptance_rate * 100)}</span>
        : <span className="text-gray-500">N/A</span>,
    },
    {
      key: 'active_orders', header: 'Active', sortable: true,
      render: (row) => row.active_orders > 0
        ? <span className="text-blue-400 font-semibold">{row.active_orders}</span>
        : <span className="text-gray-500">0</span>,
    },
  ]

  const tierColors: Record<string, string> = {
    bronze: 'bg-amber-700/30 text-amber-400',
    silver: 'bg-gray-400/20 text-gray-300',
    gold: 'bg-yellow-500/20 text-yellow-400',
    platinum: 'bg-cyan-500/20 text-cyan-300',
    diamond: 'bg-purple-500/20 text-purple-300',
  }

  const advertiserColumns: Column<AdvertiserEntry>[] = [
    {
      key: 'name', header: 'Advertiser', sortable: true,
      render: (row) => <span>{row.name}</span>,
    },
    {
      key: 'tier', header: 'Tier', sortable: true,
      render: (row) => (
        <span className={`px-2 py-0.5 rounded text-xs capitalize ${tierColors[row.tier] || 'bg-gray-500/20 text-gray-400'}`}>
          {row.tier}
        </span>
      ),
    },
    {
      key: 'orders_sourced', header: 'Orders', sortable: true,
      render: (row) => <span className="font-mono">{row.orders_sourced}</span>,
    },
    {
      key: 'conversion_rate', header: 'Conv. Rate', sortable: true,
      render: (row) => <span>{formatPercent(row.conversion_rate)}</span>,
    },
    {
      key: 'total_commission', header: 'Commission', sortable: true,
      render: (row) => <span className="text-wow-gold">{formatGold(row.total_commission)}</span>,
    },
    {
      key: 'avg_order_value', header: 'Avg Order', sortable: true,
      render: (row) => <span>{formatGold(row.avg_order_value)}</span>,
    },
  ]

  const customerColumns: Column<CustomerLTVEntry>[] = [
    { key: 'name', header: 'Customer', sortable: true },
    {
      key: 'total_gold_spent', header: 'Gold Spent', sortable: true,
      render: (row) => <span className="text-wow-gold">{formatGold(row.total_gold_spent)}</span>,
    },
    {
      key: 'order_count', header: 'Orders', sortable: true,
      render: (row) => <span className="font-mono">{row.order_count}</span>,
    },
    {
      key: 'avg_order_value', header: 'Avg Order', sortable: true,
      render: (row) => <span>{formatGold(row.avg_order_value)}</span>,
    },
    { key: 'first_order', header: 'First Order', sortable: true },
    { key: 'last_order', header: 'Last Order', sortable: true },
  ]

  return (
    <div className="space-y-6">
      {/* Time Period Selector */}
      <div className="flex justify-between items-center">
        <h2 className="text-xl font-bold">Analytics & Reports</h2>
        <select
          value={analyticsDays}
          onChange={(e) => setAnalyticsDays(parseInt(e.target.value))}
          className="select w-full sm:w-40"
        >
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={90}>Last 90 days</option>
          <option value={180}>Last 6 months</option>
          <option value={365}>Last year</option>
        </select>
      </div>

      {/* Order Volume */}
      {volumeLoading ? (
        <ChartSkeleton height="h-40" />
      ) : volumeQuery.isLoadingError ? (
        <FailedQuery query={volumeQuery} what="the order volume" />
      ) : orderVolumeData?.data ? (
        <div className="card p-6">
          <h3 className="text-lg font-bold mb-4">Order Volume</h3>
          <div className="grid grid-cols-2 md:grid-cols-5 gap-4 mb-6">
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-blue-400">
                {orderVolumeData.data.total_orders}
              </div>
              <div className="text-xs text-gray-400">Total Orders</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-green-400">
                {formatPercent(orderVolumeData.data.completion_rate)}
              </div>
              <div className="text-xs text-gray-400">Completion Rate</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-red-400">
                {formatPercent(orderVolumeData.data.cancellation_rate)}
              </div>
              <div className="text-xs text-gray-400">Cancellation Rate</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className={`text-2xl font-bold ${orderVolumeData.data.orders_change_percent >= 0 ? 'text-green-400' : 'text-red-400'}`}>
                {formatPercent(orderVolumeData.data.orders_change_percent, true)}
              </div>
              <div className="text-xs text-gray-400">vs Previous Period</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className={`text-2xl font-bold ${orderVolumeData.data.completion_rate_change >= 0 ? 'text-green-400' : 'text-red-400'}`}>
                {formatPercent(orderVolumeData.data.completion_rate_change, true)}
              </div>
              <div className="text-xs text-gray-400">Completion Rate Change</div>
            </div>
          </div>

          <div className="mt-4">
            <h4 className="text-sm text-gray-400 mb-2">Daily Order Volume</h4>
            <OrderVolumeChart data={orderVolumeData.data.daily} />
          </div>
        </div>
      ) : null}

      {/* Revenue Overview */}
      {revenueLoading ? (
        <ChartSkeleton height="h-40" />
      ) : revenueQuery.isLoadingError ? (
        <FailedQuery query={revenueQuery} what="the revenue" />
      ) : revenueData?.data ? (
        <div className="card p-6">
          <h3 className="text-lg font-bold mb-4">Revenue Overview</h3>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-wow-gold">
                {formatGold(revenueData.data.total_revenue)}
              </div>
              <div className="text-xs text-gray-400">Total Revenue</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-blue-400">
                {revenueData.data.total_orders}
              </div>
              <div className="text-xs text-gray-400">Orders</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-purple-400">
                {formatGold(revenueData.data.average_order_value)}
              </div>
              <div className="text-xs text-gray-400">Avg Order Value</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className={`text-2xl font-bold ${revenueData.data.revenue_change_percent >= 0 ? 'text-green-400' : 'text-red-400'}`}>
                {formatPercent(revenueData.data.revenue_change_percent, true)}
              </div>
              <div className="text-xs text-gray-400">vs Previous Period</div>
            </div>
          </div>

          {/* Daily Revenue Chart */}
          <div className="mt-4">
            <h4 className="text-sm text-gray-400 mb-2">Daily Revenue</h4>
            <RevenueChart data={revenueData.data.daily} />
          </div>
        </div>
      ) : null}

      {/* Service Popularity */}
      {popularityLoading ? (
        <ServiceSkeleton />
      ) : popularityQuery.isLoadingError ? (
        <FailedQuery query={popularityQuery} what="the services by revenue" />
      ) : servicePopularityData?.data ? (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Top Services */}
          <div className="card p-6">
            <h3 className="text-lg font-bold mb-4">Top Services by Revenue</h3>
            <ServicePopularityChart services={servicePopularityData.data.services} />
          </div>

          {/* Category Breakdown */}
          <div className="card p-6">
            <h3 className="text-lg font-bold mb-4">Revenue by Category</h3>
            <div className="space-y-3">
              {servicePopularityData.data.by_category.map((cat) => {
                const totalRevenue = servicePopularityData.data.by_category.reduce((sum, c) => sum + c.revenue, 0)
                const percentage = totalRevenue > 0 ? (cat.revenue / totalRevenue) * 100 : 0
                return (
                  <div key={cat.category}>
                    <div className="flex justify-between text-sm mb-1">
                      <span>{categoryName(cat.category)}</span>
                      <span className="text-wow-gold">{formatGold(cat.revenue)} ({counted(cat.orders, 'order')})</span>
                    </div>
                    <div className="w-full bg-gray-700 rounded-full h-2">
                      <div
                        className="bg-wow-gold h-2 rounded-full transition-all"
                        style={{ width: `${percentage}%` }}
                      />
                    </div>
                  </div>
                )
              })}
              {servicePopularityData.data.by_category.length === 0 && (
                <p className="text-gray-400 text-center py-4">No category data</p>
              )}
            </div>
          </div>
        </div>
      ) : null}

      {/* Peak Hours Analysis */}
      {peakHoursLoading ? (
        <div className="card p-6">
          <div className="h-5 w-44 bg-wow-accent/50 animate-pulse rounded mb-4" />
          <div className="grid grid-cols-2 gap-4 mb-6">
            {[...Array(2)].map((_, i) => (
              <div key={i} className="bg-midnight-deep rounded-lg p-4 animate-pulse text-center">
                <div className="h-8 w-8 bg-wow-accent/40 rounded mx-auto mb-2" />
                <div className="h-6 w-16 bg-wow-accent/40 rounded mx-auto mb-1" />
                <div className="h-3 w-20 bg-wow-accent/30 rounded mx-auto" />
              </div>
            ))}
          </div>
          <div className="h-32 bg-wow-accent/20 animate-pulse rounded mb-6" />
          <div className="h-24 bg-wow-accent/20 animate-pulse rounded" />
        </div>
      ) : peakHoursQuery.isLoadingError ? (
        <FailedQuery query={peakHoursQuery} what="the peak hours" />
      ) : peakHoursData?.data ? (
        <div className="card p-6">
          <h3 className="text-lg font-bold mb-4">Peak Hours Analysis</h3>
          <div className="grid grid-cols-2 gap-4 mb-6">
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl">&#9200;</div>
              <div className="text-xl font-bold text-wow-gold">{peakHoursData.data.peak_hour}</div>
              <div className="text-xs text-gray-400">Busiest Hour</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl">&#128197;</div>
              <div className="text-xl font-bold text-wow-gold">{peakHoursData.data.peak_day}</div>
              <div className="text-xs text-gray-400">Busiest Day</div>
            </div>
          </div>

          {/* Orders Heatmap */}
          <h4 className="text-sm text-gray-400 mb-2">Orders by Day & Hour</h4>
          <PeakHoursHeatmap data={peakHoursData.data.heatmap} />
        </div>
      ) : null}

      {/* Customer Retention */}
      {retentionLoading ? (
        <div className="card p-6">
          <div className="h-5 w-40 bg-wow-accent/50 animate-pulse rounded mb-4" />
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
            {[...Array(4)].map((_, i) => (
              <div key={i} className="bg-midnight-deep rounded-lg p-4 animate-pulse text-center">
                <div className="h-7 w-16 bg-wow-accent/40 rounded mx-auto mb-2" />
                <div className="h-3 w-20 bg-wow-accent/30 rounded mx-auto" />
              </div>
            ))}
          </div>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-6">
            {[...Array(4)].map((_, i) => (
              <div key={i} className="bg-gray-700/50 rounded-lg p-3 animate-pulse text-center">
                <div className="h-6 w-10 bg-wow-accent/40 rounded mx-auto mb-1" />
                <div className="h-3 w-16 bg-wow-accent/30 rounded mx-auto" />
              </div>
            ))}
          </div>
          <div className="h-32 bg-wow-accent/20 animate-pulse rounded" />
        </div>
      ) : retentionQuery.isLoadingError ? (
        <FailedQuery query={retentionQuery} what="the customer retention" />
      ) : retentionData?.data ? (
        <div className="card p-6">
          <h3 className="text-lg font-bold mb-4">Customer Retention</h3>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-blue-400">
                {retentionData.data.total_customers}
              </div>
              <div className="text-xs text-gray-400">Total Customers</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-green-400">
                {formatPercent(retentionData.data.return_rate)}
              </div>
              <div className="text-xs text-gray-400">Return Rate</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-wow-gold">
                {formatGold(retentionData.data.average_lifetime_value)}
              </div>
              <div className="text-xs text-gray-400">Avg Lifetime Value</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className={`text-2xl font-bold ${retentionData.data.churn_rate_30d > 50 ? 'text-red-400' : 'text-green-400'}`}>
                {formatPercent(retentionData.data.churn_rate_30d)}
              </div>
              <div className="text-xs text-gray-400">30-Day Churn</div>
            </div>
          </div>

          {/* Customer Segments */}
          <h4 className="text-sm text-gray-400 mb-3">Customer Segments</h4>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-6">
            <div className="bg-gray-700/50 rounded-lg p-3 text-center">
              <div className="text-xl font-bold">{retentionData.data.segments.one_time}</div>
              <div className="text-xs text-gray-400">One-Time</div>
              <div className="text-[10px] text-gray-500">1 order</div>
            </div>
            <div className="bg-blue-500/20 rounded-lg p-3 text-center">
              <div className="text-xl font-bold text-blue-400">{retentionData.data.segments.occasional}</div>
              <div className="text-xs text-gray-400">Occasional</div>
              <div className="text-[10px] text-gray-500">2-3 orders</div>
            </div>
            <div className="bg-purple-500/20 rounded-lg p-3 text-center">
              <div className="text-xl font-bold text-purple-400">{retentionData.data.segments.regular}</div>
              <div className="text-xs text-gray-400">Regular</div>
              <div className="text-[10px] text-gray-500">4-10 orders</div>
            </div>
            <div className="bg-wow-gold/20 rounded-lg p-3 text-center">
              <div className="text-xl font-bold text-wow-gold">{retentionData.data.segments.vip}</div>
              <div className="text-xs text-gray-400">VIP</div>
              <div className="text-[10px] text-gray-500">10+ orders</div>
            </div>
          </div>

          {/* Cohort Analysis */}
          {retentionData.data.cohorts.length > 0 && (
            <>
              <h4 className="text-sm text-gray-400 mb-3">Monthly Cohort Retention</h4>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-gray-400 border-b border-gray-700">
                      <th className="pb-2 pr-4">Cohort</th>
                      <th className="pb-2 pr-4">New Customers</th>
                      <th className="pb-2 pr-4">Returned</th>
                      <th className="pb-2">Retention Rate</th>
                    </tr>
                  </thead>
                  <tbody>
                    {retentionData.data.cohorts.map((cohort) => (
                      <tr key={cohort.cohort} className="border-b border-gray-700/50">
                        <td className="py-2 pr-4 font-medium">{cohort.cohort}</td>
                        <td className="py-2 pr-4">{cohort.new_customers}</td>
                        <td className="py-2 pr-4">{cohort.returned}</td>
                        <td className="py-2">
                          <span className={`px-2 py-1 rounded text-xs ${
                            cohort.retention_rate >= 30 ? 'bg-green-500/20 text-green-400' :
                            cohort.retention_rate >= 15 ? 'bg-yellow-500/20 text-yellow-400' :
                            'bg-red-500/20 text-red-400'
                          }`}>
                            {formatPercent(cohort.retention_rate)}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      ) : null}

      {/* Customer LTV & Retention Curve */}
      {ltvLoading ? (
        <ChartSkeleton height="h-40" />
      ) : ltvQuery.isLoadingError ? (
        <FailedQuery query={ltvQuery} what="the customer lifetime value" />
      ) : customerLtvData?.data ? (
        <div className="card p-6">
          <h3 className="text-lg font-bold mb-4">Customer Lifetime Value</h3>

          {/* Summary KPIs */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-wow-gold">{formatGold(customerLtvData.data.summary.avg_ltv)}</div>
              <div className="text-xs text-gray-400">Avg Lifetime Value</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-blue-400">{customerLtvData.data.summary.avg_orders}</div>
              <div className="text-xs text-gray-400">Avg Orders/Customer</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-green-400">{formatPercent(customerLtvData.data.summary.retention_30d)}</div>
              <div className="text-xs text-gray-400">30-Day Retention</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-purple-400">{formatPercent(customerLtvData.data.summary.retention_90d)}</div>
              <div className="text-xs text-gray-400">90-Day Retention</div>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">
            <div className="bg-midnight-deep rounded-lg p-3 text-center">
              <div className="text-lg font-bold text-white">{customerLtvData.data.summary.new_customers}</div>
              <div className="text-xs text-gray-400">New Customers</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-3 text-center">
              <div className="text-lg font-bold text-green-400">{customerLtvData.data.summary.returning_customers}</div>
              <div className="text-xs text-gray-400">Returning</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-3 text-center">
              <div className="text-lg font-bold text-blue-400">
                {customerLtvData.data.summary.avg_days_between_orders !== null
                  ? `${customerLtvData.data.summary.avg_days_between_orders}d`
                  : 'N/A'}
              </div>
              <div className="text-xs text-gray-400">Avg Days Between Orders</div>
            </div>
          </div>

          {/* Retention Curve */}
          {customerLtvData.data.retention_curve.length > 0 && (
            <div className="mb-6">
              <h4 className="text-sm text-gray-400 mb-2">Retention Curve (% reaching Nth order)</h4>
              <ResponsiveContainer width="100%" height={250}>
                <BarChart data={customerLtvData.data.retention_curve} margin={CHART_MARGINS}>
                  <CartesianGrid strokeDasharray="3 3" stroke={CHART_COLORS.gridLine} vertical={false} />
                  <XAxis
                    dataKey="order_number"
                    tick={{ fill: CHART_COLORS.axisText, fontSize: 11 }}
                    tickLine={false}
                    axisLine={false}
                    tickFormatter={(v: number) => `${v}${v === 1 ? 'st' : v === 2 ? 'nd' : v === 3 ? 'rd' : 'th'}`}
                  />
                  <YAxis
                    tick={{ fill: CHART_COLORS.axisText, fontSize: 11 }}
                    tickLine={false}
                    axisLine={false}
                    tickFormatter={(v: number) => formatPercent(v)}
                    domain={[0, 100]}
                  />
                  <Tooltip contentStyle={TOOLTIP_STYLE} formatter={(value) => [formatPercent(Number(value)), 'Customers']} />
                  <Bar
                    dataKey="percentage"
                    fill={CHART_COLORS.gold}
                    radius={[4, 4, 0, 0]}
                    isAnimationActive={true}
                    animationDuration={ANIMATION_DURATION}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Top Customers Table */}
          <h4 className="text-sm text-gray-400 mb-2">Top Customers by Gold Spent</h4>
          <DataTable<CustomerLTVEntry>
            columns={customerColumns}
            data={customerLtvData.data.top_customers}
            searchPlaceholder="Search customers..."
            searchKeys={['name']}
            emptyMessage="No customer data"
            emptyDescription="No customers found in this period."
            exportFilename="customer-ltv-report"
          />
        </div>
      ) : null}

      {/* Advertiser Analytics */}
      {advertiserLoading ? (
        <ChartSkeleton height="h-40" />
      ) : advertiserQuery.isLoadingError ? (
        <FailedQuery query={advertiserQuery} what="the advertiser analytics" />
      ) : advertiserData?.data ? (
        <div className="card p-6">
          <h3 className="text-lg font-bold mb-4">Advertiser Conversion Analytics</h3>

          {/* Summary KPIs */}
          <div className="grid grid-cols-2 md:grid-cols-5 gap-4 mb-6">
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-blue-400">{advertiserData.data.summary.total_sourced_orders}</div>
              <div className="text-xs text-gray-400">Orders Sourced</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-green-400">{formatPercent(advertiserData.data.summary.conversion_rate)}</div>
              <div className="text-xs text-gray-400">Conversion Rate</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-wow-gold">{formatGold(advertiserData.data.summary.total_commission_gold)}</div>
              <div className="text-xs text-gray-400">Total Commission</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-purple-400">{formatGold(advertiserData.data.summary.avg_commission_per_order)}</div>
              <div className="text-xs text-gray-400">Avg Commission/Order</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-white">{advertiserData.data.summary.completed_orders}</div>
              <div className="text-xs text-gray-400">Completed</div>
            </div>
          </div>

          {/* Tier Summary */}
          {advertiserData.data.tier_summary.length > 0 && (
            <div className="mb-6">
              <h4 className="text-sm text-gray-400 mb-3">Performance by Tier</h4>
              <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
                {advertiserData.data.tier_summary.map((ts) => (
                  <div key={ts.tier} className={`rounded-lg p-3 text-center ${tierColors[ts.tier] || 'bg-gray-700/50'}`}>
                    <div className="text-sm font-bold capitalize">{ts.tier}</div>
                    <div className="text-xs mt-1">{counted(ts.count, 'advertiser')}</div>
                    <div className="text-xs">{counted(ts.orders, 'order')}</div>
                    <div className="text-xs text-wow-gold">{formatGold(ts.commission)}</div>
                    <div className="text-[10px] text-gray-400 mt-1">Rate: {ts.rate_display}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Advertiser Table */}
          <DataTable<AdvertiserEntry>
            columns={advertiserColumns}
            data={advertiserData.data.advertisers}
            searchPlaceholder="Search advertisers..."
            searchKeys={['name']}
            emptyMessage="No advertiser data"
            emptyDescription="No advertisers have sourced orders in this period."
            exportFilename="advertiser-analytics"
          />
        </div>
      ) : null}

      {/* Booster Performance */}
      <div className="card p-6">
        <h3 className="text-lg font-bold mb-4">Booster Performance</h3>
        <DataTable<BoosterPerformanceEntry>
          columns={boosterColumns}
          data={boosterPerfData?.data ?? []}
          isLoading={boosterPerfLoading}
          from={{ query: boosterPerfQuery, what: 'the booster performance' }}
          searchPlaceholder="Search boosters..."
          searchKeys={['name']}
          onRowClick={(row) => setSelectedBooster(row)}
          emptyMessage="No boosters found"
          emptyDescription="No boosters have been registered yet."
          exportFilename="booster-performance"
        />
      </div>

      {/* Booster Trends Drill-Down */}
      <SlidePanel
        isOpen={!!selectedBooster}
        onClose={() => setSelectedBooster(null)}
        title={selectedBooster ? `${selectedBooster.name} — Performance Trends` : 'Booster Trends'}
      >
        {selectedBooster && (
          <BoosterTrendsPanel boosterId={selectedBooster.id} boosterName={selectedBooster.name} />
        )}
      </SlidePanel>
    </div>
  )
}
