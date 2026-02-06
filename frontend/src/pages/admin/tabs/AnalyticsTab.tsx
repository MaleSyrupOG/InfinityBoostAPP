import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../../context/AuthContext'
import { analyticsApi } from '../../../services/api'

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

  const { data: revenueData, isLoading: revenueLoading } = useQuery({
    queryKey: ['analytics-revenue', analyticsDays],
    queryFn: () => analyticsApi.getRevenue(analyticsDays),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: servicePopularityData, isLoading: popularityLoading } = useQuery({
    queryKey: ['analytics-services', analyticsDays],
    queryFn: () => analyticsApi.getServicePopularity(analyticsDays),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: peakHoursData, isLoading: peakHoursLoading } = useQuery({
    queryKey: ['analytics-peak-hours', analyticsDays],
    queryFn: () => analyticsApi.getPeakHours(analyticsDays),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  const { data: retentionData, isLoading: retentionLoading } = useQuery({
    queryKey: ['analytics-retention', analyticsDays],
    queryFn: () => analyticsApi.getCustomerRetention(analyticsDays > 90 ? analyticsDays : 90),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  return (
    <div className="space-y-6">
      {/* Time Period Selector */}
      <div className="flex justify-between items-center">
        <h2 className="text-xl font-bold">Analytics & Reports</h2>
        <select
          value={analyticsDays}
          onChange={(e) => setAnalyticsDays(parseInt(e.target.value))}
          className="select"
        >
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={90}>Last 90 days</option>
          <option value={180}>Last 6 months</option>
          <option value={365}>Last year</option>
        </select>
      </div>

      {/* Revenue Overview */}
      {revenueLoading ? (
        <ChartSkeleton height="h-40" />
      ) : revenueData?.data ? (
        <div className="card p-6">
          <h3 className="text-lg font-bold mb-4">Revenue Overview</h3>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-wow-gold">
                {revenueData.data.total_revenue.toLocaleString()}g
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
                {revenueData.data.average_order_value.toLocaleString()}g
              </div>
              <div className="text-xs text-gray-400">Avg Order Value</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className={`text-2xl font-bold ${revenueData.data.revenue_change_percent >= 0 ? 'text-green-400' : 'text-red-400'}`}>
                {revenueData.data.revenue_change_percent >= 0 ? '+' : ''}{revenueData.data.revenue_change_percent}%
              </div>
              <div className="text-xs text-gray-400">vs Previous Period</div>
            </div>
          </div>

          {/* Daily Revenue Chart (simple bar chart) */}
          <div className="mt-4">
            <h4 className="text-sm text-gray-400 mb-2">Daily Revenue</h4>
            <div className="flex items-end h-40 gap-1 overflow-x-auto">
              {revenueData.data.daily.slice(-30).map((day) => {
                const maxRevenue = Math.max(...revenueData.data.daily.map(d => d.revenue))
                const height = maxRevenue > 0 ? (day.revenue / maxRevenue) * 100 : 0
                return (
                  <div
                    key={day.date}
                    className="flex-1 min-w-[8px] group relative"
                  >
                    <div
                      className="bg-wow-gold/80 hover:bg-wow-gold rounded-t transition-all"
                      style={{ height: `${height}%`, minHeight: day.revenue > 0 ? '4px' : '0' }}
                    />
                    <div className="opacity-0 group-hover:opacity-100 absolute bottom-full left-1/2 -translate-x-1/2 mb-1 bg-black/90 text-xs px-2 py-1 rounded whitespace-nowrap z-10">
                      {day.date}: {day.revenue.toLocaleString()}g
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      ) : null}

      {/* Service Popularity */}
      {popularityLoading ? (
        <ServiceSkeleton />
      ) : servicePopularityData?.data ? (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Top Services */}
          <div className="card p-6">
            <h3 className="text-lg font-bold mb-4">Top Services</h3>
            <div className="space-y-3">
              {servicePopularityData.data.services.slice(0, 10).map((service, i) => (
                <div key={service.service_id} className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <span className={`text-lg font-bold ${i < 3 ? 'text-wow-gold' : 'text-gray-500'}`}>
                      #{i + 1}
                    </span>
                    <div>
                      <div className="font-medium">{service.name}</div>
                      <div className="text-xs text-gray-500">{service.category}</div>
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="text-sm text-wow-gold">{service.total_revenue.toLocaleString()}g</div>
                    <div className="text-xs text-gray-400">{service.total_orders} orders</div>
                  </div>
                </div>
              ))}
              {servicePopularityData.data.services.length === 0 && (
                <p className="text-gray-400 text-center py-4">No service data</p>
              )}
            </div>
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
                      <span className="capitalize">{cat.category.replace('_', ' ')}</span>
                      <span className="text-wow-gold">{cat.revenue.toLocaleString()}g ({cat.orders} orders)</span>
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

          {/* Hourly Distribution */}
          <h4 className="text-sm text-gray-400 mb-2">Orders by Hour</h4>
          <div className="flex items-end h-32 gap-1 mb-6">
            {peakHoursData.data.by_hour.map((hour) => {
              const maxOrders = Math.max(...peakHoursData.data.by_hour.map(h => h.orders))
              const height = maxOrders > 0 ? (hour.orders / maxOrders) * 100 : 0
              return (
                <div
                  key={hour.hour}
                  className="flex-1 group relative"
                  title={`${hour.hour_label}: ${hour.orders} orders`}
                >
                  <div
                    className="bg-blue-500/80 hover:bg-blue-500 rounded-t transition-all"
                    style={{ height: `${height}%`, minHeight: hour.orders > 0 ? '4px' : '0' }}
                  />
                  <div className="text-[10px] text-gray-500 text-center mt-1">
                    {hour.hour % 4 === 0 ? hour.hour_label.slice(0, 2) : ''}
                  </div>
                </div>
              )
            })}
          </div>

          {/* Day of Week Distribution */}
          <h4 className="text-sm text-gray-400 mb-2">Orders by Day</h4>
          <div className="flex items-end h-24 gap-2">
            {peakHoursData.data.by_day.map((day) => {
              const maxOrders = Math.max(...peakHoursData.data.by_day.map(d => d.orders))
              const height = maxOrders > 0 ? (day.orders / maxOrders) * 100 : 0
              return (
                <div key={day.day} className="flex-1 text-center">
                  <div
                    className="bg-purple-500/80 hover:bg-purple-500 rounded-t transition-all mx-auto"
                    style={{ height: `${height}%`, minHeight: day.orders > 0 ? '4px' : '0', width: '80%' }}
                  />
                  <div className="text-xs text-gray-400 mt-1">{day.day_name.slice(0, 3)}</div>
                  <div className="text-xs text-gray-500">{day.orders}</div>
                </div>
              )
            })}
          </div>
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
                {retentionData.data.return_rate}%
              </div>
              <div className="text-xs text-gray-400">Return Rate</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className="text-2xl font-bold text-wow-gold">
                {retentionData.data.average_lifetime_value.toLocaleString()}g
              </div>
              <div className="text-xs text-gray-400">Avg Lifetime Value</div>
            </div>
            <div className="bg-midnight-deep rounded-lg p-4 text-center">
              <div className={`text-2xl font-bold ${retentionData.data.churn_rate_30d > 50 ? 'text-red-400' : 'text-green-400'}`}>
                {retentionData.data.churn_rate_30d}%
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
                            {cohort.retention_rate}%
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
    </div>
  )
}
