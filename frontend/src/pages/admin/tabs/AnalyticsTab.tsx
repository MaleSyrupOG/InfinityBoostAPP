import PageTitle from '../../../components/PageTitle'
import Avatar from '../../../components/Avatar'
import { counted, formatDuration, formatGold, formatPercent } from '../../../utils/format'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { analyticsApi, categoryName } from '../../../services/api'
import type { BoosterPerformanceEntry, AdvertiserEntry } from '../../../services/api/analytics'
import BlockTitle from '../../../components/admin/charts/BlockTitle'
import { TIER_COLORS } from '../../../components/admin/charts/chartTheme'
import { RevenueChart } from '../../../components/admin/charts/RevenueChart'
import { OrderVolumeChart } from '../../../components/admin/charts/OrderVolumeChart'
import { ServicePopularityChart } from '../../../components/admin/charts/ServicePopularityChart'
import { PeakHoursHeatmap } from '../../../components/admin/charts/PeakHoursHeatmap'
import { DataTable, type Column } from '../../../components/admin/shared/DataTable'
import { SlidePanel } from '../../../components/admin/shared/SlidePanel'
import { FailedQuery } from '../../../components/ui/QueryError'
import { BoosterTrendsPanel } from '../../../components/admin/charts/BoosterTrendsPanel'
import Customers from './Customers'

const PERIODS: Record<number, string> = { 7: 'Last 7 days', 30: 'Last 30 days', 90: 'Last 90 days', 180: 'Last 6 months', 365: 'Last year' }

/** How much something went up or down. Without anything before there is nothing to say. */
function Change({ value }: { value: number | null }) {
  return (
    <div className={`text-lg sm:text-2xl font-bold ${value === null ? 'text-gray-400' : value >= 0 ? 'text-green-400' : 'text-red-400'}`}>
      {value === null ? '—' : formatPercent(value, true)}
    </div>
  )
}

function ChartSkeleton({ height = 'h-[200px]' }: { height?: string }) {
  return (
    <div className="card p-6">
      <div className="h-5 w-40 bg-wow-accent/50 animate-pulse rounded mb-4" />
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-4 mb-6">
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
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone

  const volumeQuery = useQuery({
    queryKey: ['analytics-orders', analyticsDays],
    queryFn: () => analyticsApi.getOrderVolume(analyticsDays, zone),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const { data: orderVolumeData, isLoading: volumeLoading } = volumeQuery

  const revenueQuery = useQuery({
    queryKey: ['analytics-revenue', analyticsDays],
    queryFn: () => analyticsApi.getRevenue(analyticsDays, zone),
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
    queryFn: () => analyticsApi.getPeakHours(analyticsDays, zone),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })
  const { data: peakHoursData, isLoading: peakHoursLoading } = peakHoursQuery

  const customersQuery = useQuery({
    queryKey: ['analytics-customers'],
    queryFn: () => analyticsApi.getCustomers(zone),
    enabled: isAuthenticated && hasRole(user, 'admin'),
  })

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
          <Avatar src={row.avatar} name={row.name} className="w-6 h-6 text-xs" />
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

  const advertiserColumns: Column<AdvertiserEntry>[] = [
    {
      key: 'name', header: 'Advertiser', sortable: true,
      render: (row) => <span>{row.name}</span>,
    },
    {
      key: 'tier', header: 'Tier', sortable: true,
      render: (row) => (
        <span className={`px-2 py-0.5 rounded text-xs capitalize ${TIER_COLORS[row.tier] || 'bg-gray-500/20 text-gray-400'}`}>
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

  return (
    <div className="space-y-6">
      {/* Time Period Selector */}
      <div className="flex justify-between items-center">
        <PageTitle />
        <select
          value={analyticsDays}
          onChange={(e) => setAnalyticsDays(parseInt(e.target.value))}
          className="select w-full sm:w-40"
          aria-label="Period"
        >
          {Object.entries(PERIODS).map(([days, name]) => <option key={days} value={days}>{name}</option>)}
        </select>
      </div>

      {/* Order Volume */}
      {volumeLoading ? (
        <ChartSkeleton height="h-40" />
      ) : volumeQuery.isLoadingError ? (
        <FailedQuery query={volumeQuery} what="the order volume" />
      ) : orderVolumeData?.data ? (
        <div className="card p-6">
          <BlockTitle days={PERIODS[analyticsDays]}>Order Volume</BlockTitle>
          <div className="grid grid-cols-2 xl:grid-cols-5 gap-4 mb-6">
            <div className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
              <div className="text-lg sm:text-2xl font-bold text-blue-400">
                {orderVolumeData.data.total_orders}
              </div>
              <div className="text-xs text-gray-400">Orders</div>
            </div>
            <div className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
              <div className={`text-lg sm:text-2xl font-bold ${orderVolumeData.data.completion_rate === null ? 'text-gray-400' : 'text-green-400'}`}>
                {orderVolumeData.data.completion_rate === null ? '—' : formatPercent(orderVolumeData.data.completion_rate)}
              </div>
              <div className="text-xs text-gray-400">Completion Rate</div>
            </div>
            <div className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
              <div className="text-lg sm:text-2xl font-bold text-red-400">
                {formatPercent(orderVolumeData.data.cancellation_rate)}
              </div>
              <div className="text-xs text-gray-400">Cancellation Rate</div>
            </div>
            <div className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
              <Change value={orderVolumeData.data.orders_change_percent} />
              <div className="text-xs text-gray-400">vs Previous Period</div>
            </div>
            <div className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
              <Change value={orderVolumeData.data.completion_rate_change} />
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
          <BlockTitle days={PERIODS[analyticsDays]}>Revenue Overview</BlockTitle>
          <div className="grid grid-cols-2 xl:grid-cols-4 gap-4 mb-6">
            <div className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
              <div className="text-lg sm:text-2xl font-bold text-wow-gold">
                {formatGold(revenueData.data.total_revenue)}
              </div>
              <div className="text-xs text-gray-400">Total Revenue</div>
            </div>
            <div className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
              <div className="text-lg sm:text-2xl font-bold text-blue-400">
                {revenueData.data.total_orders}
              </div>
              <div className="text-xs text-gray-400">Completed Orders</div>
            </div>
            <div className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
              <div className="text-lg sm:text-2xl font-bold text-purple-400">
                {formatGold(revenueData.data.average_order_value)}
              </div>
              <div className="text-xs text-gray-400">Avg Order Value</div>
            </div>
            <div className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
              <Change value={revenueData.data.revenue_change_percent} />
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
            <BlockTitle days={PERIODS[analyticsDays]}>Top Services by Revenue</BlockTitle>
            <ServicePopularityChart services={servicePopularityData.data.services} />
          </div>

          {/* Category Breakdown */}
          <div className="card p-6">
            <BlockTitle days={PERIODS[analyticsDays]}>Revenue by Category</BlockTitle>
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
          <BlockTitle days={PERIODS[analyticsDays]}>Peak Hours Analysis</BlockTitle>
          <div className="grid grid-cols-2 gap-4 mb-6">
            <div className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
              <div className="text-2xl">&#9200;</div>
              <div className="text-xl font-bold text-wow-gold">{peakHoursData.data.peak_hour ?? '—'}</div>
              <div className="text-xs text-gray-400">Busiest Hour</div>
            </div>
            <div className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
              <div className="text-2xl">&#128197;</div>
              <div className="text-xl font-bold text-wow-gold">{peakHoursData.data.peak_day ?? '—'}</div>
              <div className="text-xs text-gray-400">Busiest Day</div>
            </div>
          </div>

          {/* Orders Heatmap */}
          <h4 className="text-sm text-gray-400 mb-2">Orders by Day & Hour, on your clock ({zone})</h4>
          <PeakHoursHeatmap data={peakHoursData.data.heatmap} />
        </div>
      ) : null}

      {customersQuery.isLoading ? (
        <ChartSkeleton height="h-40" />
      ) : customersQuery.isLoadingError ? (
        <FailedQuery query={customersQuery} what="the customers" />
      ) : customersQuery.data?.data ? (
        <Customers data={customersQuery.data.data} />
      ) : null}

      {/* Advertiser Analytics */}
      {advertiserLoading ? (
        <ChartSkeleton height="h-40" />
      ) : advertiserQuery.isLoadingError ? (
        <FailedQuery query={advertiserQuery} what="the advertiser analytics" />
      ) : advertiserData?.data ? (
        <div className="card p-6">
          <BlockTitle days={PERIODS[analyticsDays]}>Advertiser Conversion Analytics</BlockTitle>

          {/* Summary KPIs */}
          <div className="grid grid-cols-2 xl:grid-cols-5 gap-4 mb-6">
            <div className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
              <div className="text-lg sm:text-2xl font-bold text-blue-400">{advertiserData.data.summary.total_sourced_orders}</div>
              <div className="text-xs text-gray-400">Orders Sourced</div>
            </div>
            <div className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
              <div className="text-lg sm:text-2xl font-bold text-green-400">{formatPercent(advertiserData.data.summary.conversion_rate)}</div>
              <div className="text-xs text-gray-400">Conversion Rate</div>
            </div>
            <div className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
              <div className="text-lg sm:text-2xl font-bold text-wow-gold">{formatGold(advertiserData.data.summary.total_commission_gold)}</div>
              <div className="text-xs text-gray-400">Total Commission</div>
            </div>
            <div className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
              <div className="text-lg sm:text-2xl font-bold text-purple-400">{formatGold(advertiserData.data.summary.avg_commission_per_order)}</div>
              <div className="text-xs text-gray-400">Avg Commission/Order</div>
            </div>
            <div className="bg-midnight-deep rounded-lg px-2 py-4 text-center">
              <div className="text-lg sm:text-2xl font-bold text-white">{advertiserData.data.summary.completed_orders}</div>
              <div className="text-xs text-gray-400">Completed</div>
            </div>
          </div>

          {/* Tier Summary */}
          {advertiserData.data.tier_summary.length > 0 && (
            <div className="mb-6">
              <h4 className="text-sm text-gray-400 mb-3">Performance by Tier</h4>
              <div className="grid grid-cols-2 xl:grid-cols-5 gap-3">
                {advertiserData.data.tier_summary.map((ts) => (
                  <div key={ts.tier} className={`rounded-lg p-3 text-center ${TIER_COLORS[ts.tier] || 'bg-gray-700/50'}`}>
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
        <BlockTitle days="All time">Booster Performance</BlockTitle>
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
