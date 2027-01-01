import Avatar from '../../../components/Avatar'
import { counted, formatDuration, formatGold, formatHour, formatPercent, goldColor } from '../../../utils/format'
import { availability, stateOf, TIER_COLORS } from '../../../utils/status'
import { nameOfKey } from '../../../utils/wow-constants'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { hasRole } from '../../../services/api/auth'
import { analyticsApi, categoryName } from '../../../services/api'
import type { BoosterPerformanceEntry, AdvertiserEntry } from '../../../services/api/analytics'
import PageHead from '../../../components/admin/PageHead'
import { RevenueChart } from '../../../components/admin/charts/RevenueChart'
import { OrderVolumeChart } from '../../../components/admin/charts/OrderVolumeChart'
import { ServicePopularityChart } from '../../../components/admin/charts/ServicePopularityChart'
import { PeakHoursHeatmap } from '../../../components/admin/charts/PeakHoursHeatmap'
import { DataTable, type Column } from '../../../components/admin/shared/DataTable'
import { SlidePanel } from '../../../components/admin/shared/SlidePanel'
import BlockTitle from '../../../components/ui/BlockTitle'
import { FailedQuery } from '../../../components/ui/QueryError'
import StatCard, { StatCards } from '../../../components/ui/StatCard'
import StatusBadge from '../../../components/ui/StatusBadge'
import { BoosterTrendsPanel } from '../../../components/admin/charts/BoosterTrendsPanel'
import Customers from './Customers'

const PERIODS: Record<number, string> = { 7: 'Last 7 days', 30: 'Last 30 days', 90: 'Last 90 days', 180: 'Last 6 months', 365: 'Last year' }

/** What a figure is compared with, next to how much it changed. Without anything before there is nothing to say. */
const before = (days: number) => `the ${PERIODS[days].replace('Last ', '')} before`
const thanBefore = (change: number | null, days: number) => (change === null ? undefined : `${change ? 'compared with' : 'the same as in'} ${before(days)}`)
/** And of a percentage, in points: 5% more of a percentage can be read in two ways. */
const pointsThanBefore = (change: number | null, days: number) => (
  change === null ? undefined : change === 0 ? `the same as in ${before(days)}` : `${counted(Math.abs(change), 'point')} ${change < 0 ? 'lower' : 'higher'} than in ${before(days)}`
)

function ChartSkeleton({ height = 'h-[200px]' }: { height?: string }) {
  return (
    <div className="card p-4 sm:p-6">
      <div className="h-5 w-40 bg-wow-accent/50 animate-pulse rounded mb-4" />
      <div className="grid grid-cols-2 lg:grid-cols-3 gap-4 mb-6">
        {[...Array(3)].map((_, i) => (
          <div key={i} className="bg-midnight-deep rounded-xl p-4 animate-pulse">
            <div className="h-3 w-16 bg-wow-accent/30 rounded mb-2" />
            <div className="h-6 w-20 bg-wow-accent/40 rounded" />
          </div>
        ))}
      </div>
      <div className={`${height} bg-wow-accent/20 animate-pulse rounded`} />
    </div>
  )
}

function ServiceSkeleton() {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 sm:gap-6">
      <div className="card p-4 sm:p-6">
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
      <div className="card p-4 sm:p-6">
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
        </div>
      ),
    },
    {
      key: 'is_available', header: 'Status', sortable: true,
      render: (row) => <StatusBadge kind="booster" status={availability(row.is_available)} />,
      csvValue: (row) => stateOf('booster', availability(row.is_available)).label,
    },
    {
      key: 'total_completed', header: 'Completions', sortable: true,
      render: (row) => <span className="font-mono">{row.total_completed}</span>,
    },
    {
      key: 'average_rating', header: 'Rating', sortable: true,
      render: (row) => row.average_rating !== null
        ? <span className="text-wow-gold">★ {row.average_rating.toFixed(1)}</span>
        : <span className="text-gray-500">—</span>,
    },
    {
      key: 'avg_response_minutes', header: 'Average Response', sortable: true,
      render: (row) => row.avg_response_minutes !== null
        ? <span>{formatDuration(row.avg_response_minutes)}</span>
        : <span className="text-gray-500">—</span>,
    },
    {
      key: 'acceptance_rate', header: 'Acceptance Rate', sortable: true,
      render: (row) => row.acceptance_rate !== null
        ? <span>{formatPercent(row.acceptance_rate * 100)}</span>
        : <span className="text-gray-500">—</span>,
    },
    {
      key: 'active_orders', header: 'Active Orders', sortable: true,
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
        <span className={`px-2 py-0.5 rounded text-xs font-medium ${TIER_COLORS[row.tier] || 'bg-gray-500/20 text-gray-400'}`}>
          {nameOfKey(row.tier)}
        </span>
      ),
      csvValue: (row) => nameOfKey(row.tier),
    },
    {
      key: 'orders_sourced', header: 'Orders', sortable: true,
      render: (row) => <span className="font-mono">{row.orders_sourced}</span>,
    },
    {
      key: 'conversion_rate', header: 'Completion Rate', sortable: true,
      render: (row) => <span>{formatPercent(row.conversion_rate)}</span>,
    },
    {
      key: 'total_commission', header: 'Commission', sortable: true,
      render: (row) => <span className={goldColor(row.total_commission)}>{formatGold(row.total_commission)}</span>,
    },
    {
      key: 'avg_order_value', header: 'Average Order', sortable: true,
      render: (row) => <span className={goldColor(row.avg_order_value)}>{formatGold(row.avg_order_value)}</span>,
    },
  ]

  return (
    <div className="space-y-4 sm:space-y-6">
      <PageHead>
        <select value={analyticsDays} onChange={(e) => setAnalyticsDays(parseInt(e.target.value))} className="select text-sm w-full sm:w-40" aria-label="Period">
          {Object.entries(PERIODS).map(([days, name]) => <option key={days} value={days}>{name}</option>)}
        </select>
      </PageHead>

      {/* Order Volume */}
      {volumeLoading ? (
        <ChartSkeleton height="h-40" />
      ) : volumeQuery.isLoadingError ? (
        <FailedQuery query={volumeQuery} what="the order volume" />
      ) : orderVolumeData?.data ? (
        <div className="card p-4 sm:p-6">
          <BlockTitle days={PERIODS[analyticsDays]}>Order Volume</BlockTitle>
          <StatCards className="lg:grid-cols-3 max-lg:[&>:last-child]:col-span-2">
            <StatCard
              label="Orders" value={orderVolumeData.data.total_orders} color="text-blue-400"
              change={orderVolumeData.data.orders_change_percent} note={thanBefore(orderVolumeData.data.orders_change_percent, analyticsDays)}
            />
            <StatCard
              label="Completion Rate" value={orderVolumeData.data.completion_rate === null ? undefined : formatPercent(orderVolumeData.data.completion_rate)} color="text-green-400"
              note={['of the orders that ended', pointsThanBefore(orderVolumeData.data.completion_rate_change, analyticsDays)].filter(Boolean).join(', ')}
            />
            <StatCard
              label="Cancellation Rate" value={formatPercent(orderVolumeData.data.cancellation_rate)} color={orderVolumeData.data.cancellation_rate ? 'text-red-400' : undefined}
              note="of all the orders"
            />
          </StatCards>

          <div className="mt-4">
            <h3 className="text-sm text-gray-400 mb-2">Daily Order Volume</h3>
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
        <div className="card p-4 sm:p-6">
          <BlockTitle days={PERIODS[analyticsDays]}>Revenue Overview</BlockTitle>
          <StatCards className="lg:grid-cols-3 max-lg:[&>:last-child]:col-span-2">
            <StatCard
              label="Total Revenue" value={formatGold(revenueData.data.total_revenue)} color={goldColor(revenueData.data.total_revenue)}
              change={revenueData.data.revenue_change_percent} note={thanBefore(revenueData.data.revenue_change_percent, analyticsDays)}
            />
            <StatCard label="Completed Orders" value={revenueData.data.total_orders} color="text-blue-400" />
            <StatCard label="Average Order Value" value={formatGold(revenueData.data.average_order_value)} color={goldColor(revenueData.data.average_order_value)} />
          </StatCards>

          {/* Daily Revenue Chart */}
          <div className="mt-4">
            <h3 className="text-sm text-gray-400 mb-2">Daily Revenue</h3>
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
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 sm:gap-6">
          {/* Top Services */}
          <div className="card p-4 sm:p-6">
            <BlockTitle days={PERIODS[analyticsDays]}>Top Services by Revenue</BlockTitle>
            <ServicePopularityChart services={servicePopularityData.data.services} />
          </div>

          {/* Category Breakdown */}
          <div className="card p-4 sm:p-6">
            <BlockTitle days={PERIODS[analyticsDays]}>Revenue by Category</BlockTitle>
            <div className="space-y-3">
              {servicePopularityData.data.by_category.map((cat) => {
                const totalRevenue = servicePopularityData.data.by_category.reduce((sum, c) => sum + c.revenue, 0)
                const percentage = totalRevenue > 0 ? (cat.revenue / totalRevenue) * 100 : 0
                return (
                  <div key={cat.category}>
                    <div className="flex justify-between text-sm mb-1">
                      <span>{categoryName(cat.category)}</span>
                      <span className={goldColor(cat.revenue)}>{formatGold(cat.revenue)} ({counted(cat.orders, 'order')})</span>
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
                <p className="text-sm text-gray-400 text-center py-4">Nothing sold in these days</p>
              )}
            </div>
          </div>
        </div>
      ) : null}

      {/* Peak Hours Analysis */}
      {peakHoursLoading ? (
        <div className="card p-4 sm:p-6">
          <div className="h-5 w-44 bg-wow-accent/50 animate-pulse rounded mb-4" />
          <div className="grid grid-cols-2 gap-4 mb-6">
            {[...Array(2)].map((_, i) => (
              <div key={i} className="bg-midnight-deep rounded-xl p-4 animate-pulse">
                <div className="h-3 w-20 bg-wow-accent/30 rounded mb-2" />
                <div className="h-6 w-16 bg-wow-accent/40 rounded" />
              </div>
            ))}
          </div>
          <div className="h-32 bg-wow-accent/20 animate-pulse rounded mb-6" />
          <div className="h-24 bg-wow-accent/20 animate-pulse rounded" />
        </div>
      ) : peakHoursQuery.isLoadingError ? (
        <FailedQuery query={peakHoursQuery} what="the peak hours" />
      ) : peakHoursData?.data ? (
        <div className="card p-4 sm:p-6">
          <BlockTitle days={PERIODS[analyticsDays]}>Peak Hours Analysis</BlockTitle>
          <div className="mb-6">
            <StatCards>
              <StatCard label="Busiest Hour" value={peakHoursData.data.peak_hour && formatHour(parseInt(peakHoursData.data.peak_hour))} color="text-wow-gold" />
              <StatCard label="Busiest Day" value={peakHoursData.data.peak_day} color="text-wow-gold" />
            </StatCards>
          </div>

          {/* Orders Heatmap */}
          <h3 className="text-sm text-gray-400 mb-2">Orders by Day & Hour, on your clock ({zone})</h3>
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
        <div className="card p-4 sm:p-6">
          <BlockTitle days={PERIODS[analyticsDays]}>Advertiser Conversion Analytics</BlockTitle>

          <div className="mb-6">
            <StatCards className="xl:grid-cols-5 max-xl:[&>:last-child]:col-span-2">
              <StatCard label="Orders They Brought" value={advertiserData.data.summary.total_sourced_orders} color="text-blue-400" />
              <StatCard label="Completion Rate" value={formatPercent(advertiserData.data.summary.conversion_rate)} color="text-green-400" note="of the orders that they brought" />
              <StatCard label="Total Commission" value={formatGold(advertiserData.data.summary.total_commission_gold)} color={goldColor(advertiserData.data.summary.total_commission_gold)} />
              <StatCard label="Average Commission per Order" value={formatGold(advertiserData.data.summary.avg_commission_per_order)} color={goldColor(advertiserData.data.summary.avg_commission_per_order)} />
              <StatCard label="Completed Orders" value={advertiserData.data.summary.completed_orders} />
            </StatCards>
          </div>

          {/* Tier Summary */}
          {advertiserData.data.tier_summary.length > 0 && (
            <div className="mb-6">
              <h3 className="text-sm text-gray-400 mb-3">Performance by Tier</h3>
              <div className="grid grid-cols-2 xl:grid-cols-5 gap-3">
                {advertiserData.data.tier_summary.map((ts) => (
                  <div key={ts.tier} className={`rounded-lg p-3 text-center ${TIER_COLORS[ts.tier] || 'bg-gray-700/50'}`}>
                    <div className="text-sm font-bold">{nameOfKey(ts.tier)}</div>
                    <div className="text-xs mt-1">{counted(ts.count, 'advertiser')}</div>
                    <div className="text-xs">{counted(ts.orders, 'order')}</div>
                    <div className={`text-xs ${goldColor(ts.commission)}`}>{formatGold(ts.commission)}</div>
                    <div className="text-xs text-gray-400 mt-1">Rate: {ts.rate_display}</div>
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
            emptyMessage="No advertisers yet"
            exportFilename="advertiser-analytics"
          />
        </div>
      ) : null}

      {/* Booster Performance */}
      <div className="card p-4 sm:p-6">
        <BlockTitle days="All time">Booster Performance</BlockTitle>
        <DataTable<BoosterPerformanceEntry>
          columns={boosterColumns}
          data={boosterPerfData?.data ?? []}
          isLoading={boosterPerfLoading}
          from={{ query: boosterPerfQuery, what: 'the booster performance' }}
          searchPlaceholder="Search boosters..."
          searchKeys={['name']}
          onRowClick={(row) => setSelectedBooster(row)}
          emptyMessage="No boosters yet"
          exportFilename="booster-performance"
        />
      </div>

      {/* Booster Trends Drill-Down */}
      <SlidePanel
        isOpen={!!selectedBooster}
        onClose={() => setSelectedBooster(null)}
        title={selectedBooster ? `Trends: ${selectedBooster.name}` : 'Booster Trends'}
      >
        {selectedBooster && (
          <BoosterTrendsPanel boosterId={selectedBooster.id} boosterName={selectedBooster.name} />
        )}
      </SlidePanel>
    </div>
  )
}
